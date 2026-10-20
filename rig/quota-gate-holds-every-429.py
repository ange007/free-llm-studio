#!/usr/bin/env python3
"""quota_gate holds the (key, model) of ANY 429, for as long as the 429 says (LXC 104): the hold added by
884ea3a was NIM-only; measured 2026-10-04 ~19 UTC, Gemini models were at 52-86% 429 (per-model RPD/RPM/TPM limits) with no hold.

Patches only /etc/litellm/quota_gate.py (a unified diff against origin/main at BASE, applied by exact context; a miss
exits non-zero with nothing written). The hold's list of providers is deleted (every 429 holds); `hold_hint` reads the
end the 429 gives (Gemini `retryDelay`, a per-day quota until the reset, OpenRouter `X-RateLimit-Reset`, `Retry-After`).
providers.yaml is NOT touched: there is no provider list left to configure. The live md5 is printed against BASE's.

Writes only with `--apply`, under the planner's /run/model-plan.lock (the planner ends with a gateway reload; a restart
between this script's writes would load a half-written module). Idempotent ("already installed"); the FIRST
`.bak-quota-gate-every-429` is kept; Python is syntax-checked before anything is written. Nothing is restarted here:
the steps are printed at the end.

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

SLUG = "quota-gate-every-429"
BASE = "d2753a9"
L = "devtools-stacks/litellm/"
PATCHED = {L + "quota_gate.py": "/etc/litellm/quota_gate.py"}
# md5 of each file at BASE (origin/main), measured equal to the live file on 2026-10-04 before this change.
BASE_MD5 = {L + "quota_gate.py": "e35bc7025301fca7b9d71a778f1803de"}
PLAN_LOCK = "/run/model-plan.lock"
LOCK_WAIT = float(os.environ.get("QUOTA_GATE_EVERY_429_LOCK_WAIT", "1700"))   # a model-plan run takes up to 1500 s

STEPS = """
Installed (under /run/model-plan.lock). Nothing is restarted yet. As root on the gateway:
  1. litellm-reload --why "quota_gate holds every 429 for as long as it says"      # waits for the drain, at most about 64 s
  2. journalctl -u litellm --since "-3min" --no-pager | grep -E "quota_gate|lane_wait: loaded|Traceback|ERROR" | tail
       want: no traceback; the proxy is up
  3. curl -s -o /dev/null -w "%{http_code}\\n" http://127.0.0.1:4000/health/liveliness      # 200
  4. watch:  journalctl -u litellm -f --no-pager | grep -E "quota_gate: hold|lane_wait:"
             llm-stats --stall 2        # columns holds / released; the 429 share per hour; section 2: the gemini rows
     A healthy first hour: `quota_gate: hold GEMINI_API_KEY gemini-3.6-flash for 3xxxx s until <tomorrow> (429, as the 429 said)`
     for a model whose day is spent, `for 30 s ... (429, as the 429 said)` for a per-minute one, and
     `hold MISTRAL_API_KEY <model> for 60 s` with no hint; the caller-visible 429 share falling under 5%, the Gemini
     per-model share (llm-stats section 2) falling from 50-86% to the few 429s that open each hold.
Rollback:  python3 this.py --rollback --apply   then the same litellm-reload.
"""
ROLLBACK_STEPS = """
Rolled back. Next, as root on the gateway:  litellm-reload --why "rollback quota_gate every-429 hold"
"""

DIFF = r'''
diff --git a/devtools-stacks/litellm/quota_gate.py b/devtools-stacks/litellm/quota_gate.py
index ad717dc..34edf30 100644
--- a/devtools-stacks/litellm/quota_gate.py
+++ b/devtools-stacks/litellm/quota_gate.py
@@ -29,10 +29,14 @@ A provider is spent when, and only until its own reset:
     whatever the credits file (refreshed every 15 minutes) still claims; out until the reset header, or the next
     00:00 UTC. Held in memory only - a restart forgets it, which fails open.
 
-  * a MODEL of a provider that throttles per model (`HOLD_PROVIDERS`, NIM: measured 2026-10-04, `glm-5.3` failed 43 of 48
-    attempts with 429 while the other models on the same key failed none), held after a 429 from it: out of every lane for
-    60 s, doubling to 15 min while the 429s continue, forgotten at the first success. The pool is (key env var NAME,
-    upstream model), never the provider. In memory only - a restart forgets it, which fails open. `lane_wait` reads it
+  * a MODEL after any 429 from it, whatever the provider (NIM: measured 2026-10-04, `glm-5.3` failed 43 of 48 attempts
+    with 429 while the other models on the same key failed none; Gemini limits RPM, TPM and RPD per model): out of every
+    lane for 60 s, doubling to 15 min while the 429s continue, forgotten at the first success. The pool is (key env var
+    NAME, upstream model), never the provider: a provider-wide limit is the paths above (a spent band, a 402). When the
+    429 says when its limit lifts, that is the hold (`hold_hint`): Gemini's `retryDelay` (a per-minute quota, capped at
+    15 min; a per-day one, `PerDay` in its quotaId, until the reset the body gives, else the next midnight Pacific),
+    OpenRouter's `X-RateLimit-Reset`, a `Retry-After` header. In memory only - a restart forgets it, which fails open.
+    `lane_wait` reads it
     through `spent_now` / `provider_of` / `keep` like any other spent provider, so a lane whose every link is held waits
     for the earliest hold end. One journal line per hold change (`quota_gate: hold ...`, counted by `llm-stats --stall`).
 
@@ -73,11 +77,16 @@ RESET_HEADER_RE = re.compile(r'X-RateLimit-Reset"\s*:\s*"?(\d{10,13})', re.I)
 HTTP_402_RE = re.compile(r"\b402\b")
 READ_EVERY = float(os.environ.get("QUOTA_GATE_READ_EVERY", "20"))   # seconds the answer is reused
 
-# Providers that throttle per MODEL, not per key (a 429 on one model says nothing about its neighbours): a model is held
-# after a 429 from it, HOLD_FIRST seconds, doubling on every further 429 up to HOLD_MAX.
-HOLD_PROVIDERS = ("nvidia_nim",)
+# A model is held after a 429 from it (a 429 on one model says nothing about its neighbours; a limit that is account-wide
+# is the spent-provider paths above): HOLD_FIRST seconds, doubling on every further 429 up to HOLD_MAX, unless the 429
+# names its own end (`hold_hint`).
 HOLD_FIRST = 60.0
 HOLD_MAX = 900.0
+HOLD_DAY_MAX = 25 * 3600.0             # a per-day hold lasts until the reset, never longer than a day and an hour
+DAY_RESET_ZONE = {"gemini": "America/Los_Angeles"}   # where a provider's day starts when its 429 gives no end (default UTC)
+PACIFIC_FALLBACK = -7 * 3600           # no tz database here: PDT, which ends the hold early, never late
+RETRY_DELAY_RE = re.compile(r'"retryDelay"\s*:\s*"(\d+(?:\.\d+)?)s"')    # Google's RetryInfo, in seconds
+PER_DAY_RE = re.compile(r"PerDay|per-day", re.I)                         # a Google quotaId, OpenRouter's band
 # litellm loads a callback by file path WITHOUT registering the module, so the gateway has two copies of this file (the
 # callback's, and the one `lane_wait` imports): the holds live in a module both find in sys.modules.
 HOLDS = sys.modules.setdefault("rig_quota_holds", types.ModuleType("rig_quota_holds")).__dict__.setdefault("rows", {})
@@ -134,7 +143,17 @@ def _month_start_after(epoch):
     return float(calendar.timegm((year, month, 1, 0, 0, 0)))
 
 
-def _next_midnight(epoch):
+def _next_midnight(epoch, zone=None):
+    """Epoch of the next 00:00 in `zone` (an IANA name), UTC when there is none; Pacific without a tz database is PDT."""
+    if zone:
+        try:
+            import datetime
+            import zoneinfo
+            local = datetime.datetime.fromtimestamp(epoch, zoneinfo.ZoneInfo(zone))
+            return (local + datetime.timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
+        except Exception:                                   # noqa: BLE001 - no tz data
+            if zone == "America/Los_Angeles":
+                return float((int(epoch + PACIFIC_FALLBACK) // 86400 + 1) * 86400 - PACIFIC_FALLBACK)
     return float((int(epoch) // 86400 + 1) * 86400)
 
 
@@ -278,13 +297,11 @@ def _key_name(value):
 
 
 def pool_of(provider, model, api_key):
-    """`(key env name, upstream model)` of a call to a per-model-throttled provider, else None."""
-    if provider not in HOLD_PROVIDERS:
-        return None
+    """`(key env name, upstream model)` of a call, the provider's own prefix taken off the model; None without a model."""
     model = str(model or "")
-    for prefix in (provider + "/", "nim/"):
-        if model.startswith(prefix):
-            model = model[len(prefix):]
+    head = model.split("/", 1)[0]
+    if "/" in model and PREFIX_OF.get(head, head) == provider:
+        model = model.split("/", 1)[1]
     return (_key_name(api_key), model) if model else None
 
 
@@ -292,18 +309,55 @@ def hold_label(pool):
     return "%s%s %s" % (HOLD_TAG, pool[0], pool[1])
 
 
-def hold_on_429(pool, now):
-    """Hold `pool` after a 429 from it; `(step, until)` when the hold changed, None for a 429 that was already in flight
-    when the hold began. A 429 within one step after the hold ended is the model still failing: the step doubles; a later
-    one (or the first) starts again at HOLD_FIRST."""
-    row = HOLDS.get(pool)
-    if row and now < row[0]:
+def _epoch_of(raw, now):
+    """A reset given as a number: milliseconds or seconds since the epoch, else seconds from now."""
+    raw = _number(raw)
+    if raw is None or raw <= 0:
         return None
+    return raw / 1000.0 if raw > 1e11 else raw if raw > 1e9 else now + raw
+
+
+def hold_hint(provider, text, headers, now):
+    """The epoch a 429 says its limit lifts, else None. Google: `retryDelay`; a per-day quota (`PerDay`) holds until that
+    reset, else the next midnight of the provider's day, never past HOLD_DAY_MAX; any other hint is capped at HOLD_MAX.
+    OpenRouter: `X-RateLimit-Reset` in the body. Headers (lower-case names): `retry-after`, `x-ratelimit-reset`."""
+    text, headers = text or "", headers or {}
+    until = None
+    found = RETRY_DELAY_RE.search(text)
+    if found:
+        until = now + float(found.group(1))
+    else:
+        found = RESET_HEADER_RE.search(text)
+        until = _epoch_of(found.group(1), now) if found else None
+    for name in ("retry-after", "x-ratelimit-reset"):
+        if until is None:
+            until = _epoch_of(headers.get(name), now)
+    if PER_DAY_RE.search(text):
+        if until is None or until <= now:
+            until = _next_midnight(now, DAY_RESET_ZONE.get(provider))
+        return min(until, now + HOLD_DAY_MAX)
+    return None if until is None else min(until, now + HOLD_MAX)
+
+
+def hold_on_429(pool, now, until=None):
+    """Hold `pool` after a 429 from it; `(length, until)` when the hold changed, None for a 429 that was already in flight
+    when the hold began. `until` is what the 429 itself said (`hold_hint`); a hold already as long is left alone. Without
+    one, a 429 within one step after the hold ended is the model still failing: the step doubles; a later one (or the
+    first) starts again at HOLD_FIRST."""
+    row = HOLDS.get(pool)
     step = HOLD_FIRST
-    if row and now - row[0] <= row[1]:
-        step = min(row[1] * 2, HOLD_MAX)
-    HOLDS[pool] = (now + step, step)
-    return step, now + step
+    if until is not None:
+        until = max(until, now + 1.0)
+        if row and until <= row[0] + 1.0:
+            return None
+    else:
+        if row and now < row[0]:
+            return None
+        if row and now - row[0] <= row[1]:
+            step = min(row[1] * 2, HOLD_MAX)
+        until = now + step
+    HOLDS[pool] = (until, step)
+    return until - now, until
 
 
 def hold_released(pool):
@@ -315,7 +369,7 @@ def holds_now(now):
     """{label: (until, why, False)} for every hold still running; one a whole step past its end is dropped."""
     for pool in [p for p, row in HOLDS.items() if row[0] + row[1] <= now]:
         del HOLDS[pool]
-    return {hold_label(p): (row[0], "%s answered 429, held %d s" % (p[1], row[1]), False)
+    return {hold_label(p): (row[0], "%s answered 429, held until %s" % (p[1], time.strftime("%H:%M UTC", time.gmtime(row[0]))), False)
             for p, row in list(HOLDS.items()) if now < row[0]}
 
 
@@ -444,7 +498,7 @@ class QuotaGate(CustomLogger):
             pass
 
     def _hold_from(self, kwargs, params, failed):
-        """A 429 from a per-model-throttled model holds it (growing); any success from it ends the hold."""
+        """A 429 from a model holds it (as long as the 429 says, else growing); any success from it ends the hold."""
         model = str(kwargs.get("model") or params.get("model") or "")
         provider = str(params.get("custom_llm_provider") or kwargs.get("custom_llm_provider") or "")
         if not provider:
@@ -462,11 +516,18 @@ class QuotaGate(CustomLogger):
         if not (getattr(error, "status_code", None) == 429 or type(error).__name__ == "RateLimitError"
                 or str(error).startswith("litellm.RateLimitError")):
             return
-        changed = hold_on_429(pool, time.time())
+        now = time.time()
+        try:                                                # litellm keeps the upstream's headers here; `.response` is a stand-in
+            headers = {str(k).lower(): v for k, v in dict(getattr(error, "litellm_response_headers", None) or {}).items()}
+        except Exception:                                   # noqa: BLE001 - no headers is no hint
+            headers = {}
+        hint = hold_hint(provider, "%s %s" % (error, kwargs.get("traceback_exception") or ""), headers, now)
+        changed = hold_on_429(pool, now, hint)
         if changed:
             self._read_at = 0.0
-            print("quota_gate: hold %s %s for %d s until %s (429)"
-                  % (pool[0], pool[1], changed[0], time.strftime("%H:%M:%S UTC", time.gmtime(changed[1]))))
+            print("quota_gate: hold %s %s for %d s until %s (429%s)"
+                  % (pool[0], pool[1], changed[0], time.strftime("%Y-%m-%d %H:%M:%S UTC", time.gmtime(changed[1])),
+                     ", as the 429 said" if hint else ""))
 
     def _verdict(self):
         now = time.time()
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
        if state != "done":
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
