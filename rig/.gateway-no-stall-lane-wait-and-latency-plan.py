#!/usr/bin/env python3
"""The gateway no-stall change on the gateway (LXC 104): lane_wait replaces rpm_gate, a deployment's timeout and place
follow its own latency, rpm at two levels. Tasks rig-model-2026-10-04-gateway-p2/p3/p4; design and review in
docs/research/2026-10-04-gateway-no-stall-design{,-review,-preinstall-review}.md.

  new     /etc/litellm/lane_wait.py, live_timeout.py, latency_plan.py
  patched /etc/litellm/chain_deadline.py, stream_deadline.py, last_chance.py, last_chance_gate.py;
          /usr/local/bin/model-plan, quota-replan, litellm-reload, llm-stats, litellm-memory-watch
  config  config.yaml: `- rpm_gate.handler` -> `- lane_wait.handler` (callbacks stay at 9); providers.yaml: rpm comment block
  kept    /etc/litellm/rpm_gate.py stays on disk (inert once unlisted); `--remove-rpm-gate --apply` deletes it AFTER the
          restart is verified

Nothing is restarted or enabled here; the steps are printed at the end. Writes only with `--apply`, under the planner's
/run/model-plan.lock (a model-plan run that read the old callbacks must not write them back), the new modules and patched
files first and the callbacks line LAST: a gateway restarted between any two writes starts.

Code files are unified diffs against origin/main at BASE, applied by exact context (a miss exits non-zero, nothing is
written); each live md5 is printed against BASE's. config.yaml and providers.yaml are changed by their keys (timers rewrite
them). Idempotent ("already installed"); the FIRST `.bak-<slug>` of each file is kept; Python and shell are syntax-checked.

Usage:  python3 this.py [--root DIR] [--apply] | --rollback [--apply] | --remove-rpm-gate [--apply]
        (no --apply: say what would happen; --root prefixes every path, for a rehearsal)
"""
import argparse
import ast
import hashlib
import io
import os
import shutil
import subprocess
import sys

SLUG = "gateway-no-stall"
BASE = "7c86985"
L = "devtools-stacks/litellm/"
# repo path -> live path (an existing file, patched in place; its mode is kept)
PATCHED = {
    L + "model-plan": "/usr/local/bin/model-plan",
    L + "quota-replan": "/usr/local/bin/quota-replan",
    L + "litellm-reload": "/usr/local/bin/litellm-reload",
    L + "llm-stats": "/usr/local/bin/llm-stats",
    L + "litellm-memory-watch": "/usr/local/bin/litellm-memory-watch",
    L + "chain_deadline.py": "/etc/litellm/chain_deadline.py",
    L + "stream_deadline.py": "/etc/litellm/stream_deadline.py",
    L + "last_chance.py": "/etc/litellm/last_chance.py",
    L + "last_chance_gate.py": "/etc/litellm/last_chance_gate.py",
}
# repo path -> (live path, mode): a new file; one that exists and differs is never overwritten
NEW = {
    L + "lane_wait.py": ("/etc/litellm/lane_wait.py", 0o644),
    L + "live_timeout.py": ("/etc/litellm/live_timeout.py", 0o644),
    L + "latency_plan.py": ("/etc/litellm/latency_plan.py", 0o644),
}
# repo path -> live path: removed (moved aside as .bak-<slug>) only when it is still exactly the file at BASE
GONE = {L + "rpm_gate.py": "/etc/litellm/rpm_gate.py"}
CONFIG = "/etc/litellm/config.yaml"
POLICY = "/etc/litellm/providers.yaml"
CALLBACK_OLD = "  - rpm_gate.handler\n"
CALLBACK_NEW = "  - lane_wait.handler\n"
POLICY_MARK = "# Per-minute request limits (rpm), at two levels."
# md5 of each patched / removed file at BASE (origin/main, measured equal to the live files on 2026-10-04, after the
# GitHub Copilot install): what the live file should be before.
BASE_MD5 = {
    "devtools-stacks/litellm/model-plan": "ac20ac20d0260d34b9ad8014e053b9b1",
    "devtools-stacks/litellm/quota-replan": "78f6a5191117a4aa273acf43f69818be",
    "devtools-stacks/litellm/litellm-reload": "37b5c09d67ff0bcaafaffad2a542462e",
    "devtools-stacks/litellm/llm-stats": "17789841097114e68e48687caacbe471",
    "devtools-stacks/litellm/litellm-memory-watch": "119a9e2e254f7e6c849bcf200390f71c",
    "devtools-stacks/litellm/chain_deadline.py": "84231f4dee9ee35ebbb623f62ba55d1a",
    "devtools-stacks/litellm/stream_deadline.py": "efb44f273ad2b9867b1795c6a5d1097d",
    "devtools-stacks/litellm/last_chance.py": "16d6fa7ef40436c2a74bd649e8ea1c24",
    "devtools-stacks/litellm/last_chance_gate.py": "a8c1de3aff1b77dbdce00a0b1bf0a357",
    "devtools-stacks/litellm/rpm_gate.py": "1738fd049125b598e8e7c3eeba1078fb",
}
POLICY_HEAD = """# Per-minute request limits (rpm), at two levels. 0 or absent means NO LIMIT at that level.
#   provider_rpm:                  what the provider (account) accepts per minute, shared by all of its models and lanes.
#   model_limits.<provider>.<model>.rpm (or model_rpm.<pattern>):  what one model accepts.
# A model is held to the smaller of the two. When it is at its limit the router stops offering it and the walk
# moves on; when every link of a lane is at its limit or cooling, lane_wait.py waits for the earliest return
# (no pacing callback). A provider in per_model_providers counts per model, so its provider_rpm is each model's
# default there: a model's own figure replaces it (0 = that model is unlimited). Lane rows carry no rpm - a lane
# is limited by its chain and its waits - so the ceilings bind the by-name groups (model-plan share_account_rates).

"""
STEPS = """
Installed on the gateway (under /run/model-plan.lock; the callbacks line was changed LAST, rpm_gate.py is still on disk).
Nothing is restarted yet. Do steps 1-3 right away: the first planner write after this restarts the gateway anyway.
As root on the gateway, in this order:

  1. model-plan --apply                         # preview only (writes config.yaml.proposed): STOP if it shows any by-name
                                                # `rpm` change (today the new figures equal the old ones)
  2. litellm-reload --why "gateway no-stall: lane_wait replaces rpm_gate"
                                                # ONE restart: new callback module + the modules it imports. It drains
                                                # in-flight requests first (a lane_wait sleeper counts as in flight; the
                                                # journal shows it defers about 64 s at most, then restarts);
                                                # TimeoutStopSec is 20 s and chain_deadline keeps max_retries=0, so a
                                                # request still running at the stop is cut - the room retries it.
  3. journalctl -u litellm --since -3min | grep -E "lane_wait: loaded|chain_deadline: loaded|Traceback"
                                                # lane_wait and chain_deadline loaded, no traceback
     curl -s localhost:4000/health/readiness    # ready
  4. model-plan --adapt                         # one read of the spend log by hand; prints what moved (timeouts only
                                                # are written to config.yaml and need no restart). The timer does this
                                                # every 5 minutes from now on (quota-replan).
  5. llm-stats --stall 3                        # the three numbers; "no lines" is said, never 0%
  6. python3 <this script> --remove-rpm-gate --apply
                                                # ONLY after 3 shows the restart is healthy: deletes the unlisted
                                                # rpm_gate.py (refuses while config.yaml still lists it)
  later: journalctl -u litellm | grep "lane_wait:"   # waited / gave up lines; every caller 429 on a room key must be
                                                # preceded by "gave up ... out of quota until <ISO T>"

Rollback:
  python3 <this script> --rollback --apply && litellm-reload --force --why "rollback gateway no-stall" && model-plan --apply --write
It restores each file's .bak-gateway-no-stall (rpm_gate.py first, if it was removed), turns `lane_wait.handler` back into
`rpm_gate.handler` BEFORE it sets lane_wait.py aside, and removes the rpm comment block; the planner run then drops what
`--adapt` wrote (raised timeouts, model_info.adapt, lane orders moved by slow marks). The timer's `--adapt` fails
harmlessly (exit 2: not 10) on the old planner.
"""

DIFF = r'''
diff --git a/devtools-stacks/litellm/chain_deadline.py b/devtools-stacks/litellm/chain_deadline.py
index 7e1be38..e3e30bf 100644
--- a/devtools-stacks/litellm/chain_deadline.py
+++ b/devtools-stacks/litellm/chain_deadline.py
@@ -18,7 +18,8 @@ Whose patience the bound is taken from - the room's, because a room is the calle
     `stream` False. After 300 s the room has hung up and is already sending its next attempt; anything the
     gateway still does for the first one is work nobody reads, on a quota the retry needs.
-  * rpm_gate.py may hold a room's call up to `RPM_WAIT_MAX` = 30 s before the router starts it.
-  * so the chain gets 300 - 30 - 30 = 240 s from its first attempt (`CHAIN_DEADLINE_SECONDS`): the last 30 s
-    are margin for the answer to travel back and for the proxy's own pre-call work. 240 s is also two of the
+  * the chain gets 300 - 30 - 30 = 240 s from its first attempt (`CHAIN_DEADLINE_SECONDS`): the last 30 s
+    are margin for the answer to travel back and for the proxy's own pre-call work, and 30 s were once held
+    back for rpm_gate's wait (deleted; lane_wait.py now waits INSIDE this budget - its bound is
+    min(deadline, start + 240 s) - 20 s - so the figure is kept until a measured change). 240 s is also two of the
     120 s link timeouts the agent lanes carry, so a head plus one full link still fit.
   * the bridge's own stall rungs (`STALL_ERROR_SECONDS` 600, `STALL_SILENT_SECONDS` 2700) are far looser and
@@ -37,4 +38,7 @@ can carry it):
     at 200 s cannot hold the request past 240 s. The head's first attempt starts with 240 s left, so a
     120 s row is untouched; only a row asking for more than the budget (the 300 s local rows) is shortened.
+    The row's timeout is first taken from config.yaml (`live_timeout.py`: `model-plan --adapt` moves it with
+    the deployment's measured latency without a restart) and THEN capped here, so the planner's value can
+    never outlive the remaining budget - the cap is the last step, whatever any other module adds.
   * a stream: stream_deadline.py asks `chain_deadline_of()` and cuts a stream that has not produced an answer
     by the chain deadline - head or link - into the same fallback path, which then stops here. A stream that
@@ -53,4 +57,10 @@ from litellm.integrations.custom_logger import CustomLogger
 from litellm.router import Router
 
+sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
+try:
+    import live_timeout
+except Exception:                                                 # noqa: BLE001 - the rows' own timeouts stand
+    live_timeout = None
+
 CHAIN_SECONDS = float(os.environ.get("CHAIN_DEADLINE_SECONDS", "240"))
 LEAD_SECONDS = float(os.environ.get("LEAD_DEADLINE_SECONDS", "900"))
@@ -112,4 +122,10 @@ def _state(kwargs, create=False):
 
 
+def chain_clock(kwargs, create=False):
+    """The request's `rig_chain` record (`start`, `deadline`, `attempts`), or None. `create` stamps it now.
+    For lane_wait.py, which needs the clock before the first link is opened."""
+    return _state(kwargs, create)
+
+
 def chain_deadline_of(litellm_params):
     """The absolute deadline stamped on this call's request, or None. For stream_deadline.py."""
@@ -197,4 +213,13 @@ async def _make_call(self, original_function, *args, **kwargs):
 def _get_timeout(self, kwargs, data):
     value = _original_get_timeout(self, kwargs=kwargs, data=data)
+    try:
+        # The row's own value, as config.yaml has it now (model-plan --adapt), unless the caller set one.
+        if live_timeout is not None and value == (data or {}).get("timeout"):
+            meta = _metadata(kwargs) or {}
+            row = live_timeout.row_timeout(meta.get("deployment_model_name"), meta.get("deployment"))
+            if row is not None:
+                value = row
+    except Exception:                                             # noqa: BLE001 - keep the row's own value
+        pass
     try:
         state = _state(kwargs)
@@ -204,5 +229,17 @@ def _get_timeout(self, kwargs, data):
         if left <= 0:
             left = 1.0
-        if value is None or (isinstance(value, (int, float)) and float(value) > left):
+        capped = value is None or (isinstance(value, (int, float)) and float(value) > left)
+        # The spend log carries `spend_logs_metadata` on every row: tag the attempt whose timeout the chain's own
+        # budget shortened, so `model-plan --adapt` does not charge that timeout to the deployment (latency_plan).
+        meta = _metadata(kwargs)
+        if isinstance(meta, dict):
+            tag = meta.get("spend_logs_metadata")
+            if capped and isinstance(tag, dict):
+                tag["rig_capped"] = True
+            elif capped:
+                meta["spend_logs_metadata"] = {"rig_capped": True}
+            elif isinstance(tag, dict):
+                tag.pop("rig_capped", None)
+        if capped:
             return left
     except Exception:                                             # noqa: BLE001 - keep the row's own value
diff --git a/devtools-stacks/litellm/lane_wait.py b/devtools-stacks/litellm/lane_wait.py
new file mode 100644
index 0000000..1bc6bb6
--- /dev/null
+++ b/devtools-stacks/litellm/lane_wait.py
@@ -0,0 +1,321 @@
+# -*- coding: utf-8 -*-
+"""A request whose whole lane is out of capacity waits for the earliest return instead of failing at once
+(rig-model-2026-10-04-gateway-p2-an-exhausted-lane-waits-for-its-earliest-return; design and independent
+review in docs/research/2026-10-04-gateway-no-stall-design{,-review}.md - the review wins where they differ).
+
+Measured on the gateway 2026-10-03/04 (LXC 104, litellm 1.99.0): 3,125 of 7,950 `POST /chat/completions` (39%)
+were answered 429 in the flood night, and the room's SDK answered each with up to five more attempts after a
+blind 8-64 s backoff. LiteLLM never waits: `should_retry_this_error` raises as soon as no healthy deployment
+exists, and "Try again in 60 seconds" is the configured cooldown, not the time left.
+
+What this does. ONE class-level wrap, `Router.acompletion` - the proxy calls it once per chat request and the
+fallback recursion never goes through it (`async_function_with_fallbacks` is re-entered on every hop, so a wrap
+there would sleep mid-chain; that was the design's seam bug, found by the review). When the walk of the whole
+chain has failed:
+
+  * the earliest instant any link of the chain can take the request is computed from what the router and the
+    gateway already know: a cooling deployment's `timestamp + cooldown_time` (router.cooldown_cache), a spent
+    provider's return time (quota_gate.spent_now). A link that is neither cooling nor spent (a router `rpm`
+    ceiling, a provider's 429 not yet cooled) has no known return: a short 2/4/8/15/30 s backoff stands in;
+  * if that instant is inside the bound, the request sleeps to it and the chain is walked again with the same
+    kwargs (the `rig_chain` record in the metadata survives, so chain_deadline still counts attempts and still
+    refuses a link with under 20 s left);
+  * otherwise the request ends at once with one `LaneOutOfQuota` (a 429): "all providers for lane X are out of
+    quota until <ISO T>" - when T is known (every link cooling or spent); with the original error when it is not.
+
+The bound is `min(rig_chain deadline, rig_chain start + CHAIN_SECONDS) - CHAIN_MIN_LINK_SECONDS`: the room's
+patience is 300 s per attempt (openhands-sdk), and the bridge key `oh-telegram-*`, which may wait too, is also
+admitted to `lead` whose own budget is 900 s. Never derived from that 900: a wait bounded only by the request's
+own deadline could hold a 300 s client for 880 s.
+
+Who waits: a room key (`room-<cid8>-...`) or the bridge's shared key (`oh-telegram-...`), non-streaming chat
+completions only. Interactive chats (open-webui sets no timeout), the master key and anything that is not a
+chat completion get the answer they got before. A started stream is never re-run because no stream waits.
+
+Stagger. 45 sleepers waking in the same second would hit the returning link together. Waiters take one
+`asyncio.Lock` per lane (FIFO), re-read the earliest return, and are released one per `LANE_WAIT_STAGGER`
+seconds; a waiter whose link was cooled again by the one before it goes back to sleep without walking.
+A cancelled task cancels the sleep (`CancelledError` is a BaseException and is never caught here); but the proxy cancels a
+NON-streaming request only when it is torn down, not on a client hang-up, so a client that left keeps its waiter until the
+bound (one walk nobody reads). The shared bridge key also makes direct `review-static` / `arbiter` calls with a 150 s client
+timeout: those lanes never wait (`NO_WAIT_LANES`).
+
+One journal line per request that waited or gave up (`lane_wait: ...`); no second set of books.
+
+This replaces `rpm_gate.py` (498 lines, deleted in the same change). rpm_gate decided before the call, once, and
+only when every link looked out of budget, so it never saw a chain that went bad during the walk; its own
+journal shows 21 waits and 6 give-ups in 24 h against thousands of completions, and "500 eligible, 0 waited"
+since the 10:06 restart. A router `rpm` ceiling is covered here: a link at its limit is filtered by the router,
+the walk fails, and the backoff above polls until the minute window frees.
+"""
+import asyncio
+import os
+import random
+import re
+import sys
+import time
+
+sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
+
+try:
+    import litellm
+    from litellm.integrations.custom_logger import CustomLogger
+    from litellm.router import Router
+    _BASE_ERROR = litellm.RateLimitError
+except Exception:                                            # noqa: BLE001 - tests import the pure helpers without litellm
+    litellm = None
+    Router = None
+    _BASE_ERROR = Exception
+
+    class CustomLogger(object):                              # type: ignore[no-redef]
+        pass
+
+CHAIN_SECONDS = float(os.environ.get("CHAIN_DEADLINE_SECONDS", "240"))
+MIN_LINK_SECONDS = float(os.environ.get("CHAIN_MIN_LINK_SECONDS", "20"))
+# Seconds between two released waiters of one lane, and the random spread on top of a sleep's end.
+STAGGER = float(os.environ.get("LANE_WAIT_STAGGER", "1.0"))
+JITTER = float(os.environ.get("LANE_WAIT_JITTER", "1.0"))
+# Stand-in for "no return time is known" (a router rpm ceiling, a provider 429 not yet cooled): poll after these.
+BACKOFF = (2.0, 4.0, 8.0, 15.0, 30.0)
+MAX_WALKS = 8                       # walks of one request, the first included
+MAX_CHAIN = 16                      # a chain longer than this is a cycle or a mistake
+
+# A room's virtual key as `room_keys.py` writes it, and the bridge's shared key (`bridge.py` hands it to a
+# canvas room whose own key is missing). Both are the agent server's client with its 300 s timeout.
+ROOM_KEY = re.compile(r"^room-[0-9a-f]{8}-")
+SHARED_AGENT_KEYS = ("oh-telegram-",)
+# Lanes the bridge calls directly on the shared key with a client timeout (150 s, rigcore/gateway.py) shorter than the bound.
+NO_WAIT_LANES = tuple(w for w in os.environ.get("LANE_WAIT_NO_WAIT_LANES", "review-static,arbiter").split(",") if w)
+# 4xx other than these is the request's own fault: no capacity coming back changes the answer.
+RETRYABLE_4XX = (408, 429)
+
+_now = time.time
+_sleep = asyncio.sleep
+_LANES = {}                         # lane -> asyncio.Lock, one FIFO queue per lane
+
+
+def _say(text):
+    try:
+        sys.stderr.write("lane_wait: %s\n" % text)
+        sys.stderr.flush()
+    except Exception:                                        # noqa: BLE001 - never break a request
+        pass
+
+
+def waits_allowed(key_alias):
+    """Whether a caller's client timeout is known well enough to make it wait."""
+    name = str(key_alias or "")
+    return bool(ROOM_KEY.match(name)) or name.startswith(SHARED_AGENT_KEYS)
+
+
+def chain_of(router, alias):
+    """`alias` and every group its fallbacks can reach, in order, without repeating."""
+    fallbacks = getattr(router, "fallbacks", None) or []
+    seen, order, pending = set(), [], [str(alias)]
+    while pending and len(order) < MAX_CHAIN:
+        name = pending.pop(0)
+        if name in seen:
+            continue
+        seen.add(name)
+        order.append(name)
+        for entry in fallbacks:
+            if not isinstance(entry, dict):
+                continue
+            for key, targets in entry.items():
+                if str(key) == name and isinstance(targets, (list, tuple)):
+                    pending.extend(str(target) for target in targets)
+    return order
+
+
+def bound_of(state):
+    """Latest instant a wait may end: min(deadline, start + CHAIN_SECONDS) - MIN_LINK_SECONDS, or None.
+
+    CHAIN_SECONDS is the room's patience, so the `lead` budget (900 s) is deliberately not what limits it."""
+    try:
+        return min(float(state["deadline"]), float(state["start"]) + CHAIN_SECONDS) - MIN_LINK_SECONDS
+    except Exception:                                        # noqa: BLE001 - no clock, no wait
+        return None
+
+
+def returns(router, alias, now, spent=None):
+    """`[(deployment id, instant or None)]` for every deployment of the lane's chain: when it can take a request.
+
+    An instant for a cooling deployment (router cooldown cache) or a provider known to be spent
+    (`quota_gate`); None for one that is neither - it is available as far as those books say, so whatever
+    stopped it (an rpm ceiling, a provider 429 not yet counted) has no known end."""
+    deployments = []
+    for group in chain_of(router, alias):
+        deployments.extend(d for d in (router.get_model_list(model_name=group) or []) if isinstance(d, dict))
+    ids = [str((d.get("model_info") or {}).get("id") or "") for d in deployments]
+    cooling = {}
+    try:
+        for model_id, info in router.cooldown_cache.get_active_cooldowns([i for i in ids if i], None) or []:
+            stamp = float(info.get("timestamp") or 0)
+            length = float(info.get("cooldown_time") or getattr(router, "cooldown_time", 0) or 0)
+            cooling[model_id] = stamp + length
+    except Exception:                                        # noqa: BLE001 - unreadable: nobody is known to cool
+        cooling = {}
+    out = []
+    for model_id, deployment in zip(ids, deployments):
+        when = cooling.get(model_id)
+        if when is None and spent:
+            try:
+                import quota_gate
+                provider, _free = quota_gate.provider_of(deployment)
+                if not quota_gate.keep(deployment, spent):
+                    when = float(spent[provider][0])
+            except Exception:                                # noqa: BLE001
+                when = None
+        out.append((model_id, when if (when is None or when > now) else None))
+    return out
+
+
+def earliest(rows):
+    """`(instant, precise)`: the earliest return, and whether every link had a known one. `(None, False)` when
+    the chain has no deployment at all (nothing to wait for)."""
+    if not rows:
+        return None, False
+    known = [when for _id, when in rows if when is not None]
+    if len(known) == len(rows):
+        return min(known), True
+    return None, False
+
+
+def client_error(error):
+    code = getattr(error, "status_code", None)
+    return isinstance(code, int) and 400 <= code < 500 and code not in RETRYABLE_4XX
+
+
+def rate_limited(error):
+    code = getattr(error, "status_code", None)
+    if code == 429:
+        return True
+    return type(error).__name__ in ("RateLimitError", "RouterRateLimitError", "RouterRateLimitErrorBasic")
+
+
+def iso(epoch):
+    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(epoch))
+
+
+class LaneOutOfQuota(_BASE_ERROR):
+    """A 429 that says when the lane is back: every link is cooling or spent and the earliest return is past
+    what the request may wait."""
+
+    def __init__(self, lane, until):
+        self.lane, self.until = lane, until
+        text = "all providers for lane %s are out of quota until %s" % (lane, iso(until))
+        if litellm is not None:
+            super().__init__(message=text, llm_provider="gateway", model=str(lane))
+        else:
+            super().__init__(text)
+
+
+def _lane_lock(alias):
+    lock = _LANES.get(alias)
+    if lock is None:
+        lock = _LANES[alias] = asyncio.Lock()
+    return lock
+
+
+def _spent_now():
+    try:
+        import quota_gate
+        return quota_gate.spent_now(_now())
+    except Exception:                                        # noqa: BLE001 - no verdict, nothing is spent
+        return {}
+
+
+async def _walk_again(router, alias, error, state, walked):
+    """Decide what follows a failed walk: sleep to the earliest return (and return), or raise.
+
+    Raises `error` itself when there is nothing to wait for or the wait does not fit, `LaneOutOfQuota` when
+    the return is known and past the bound."""
+    if getattr(error, "_rig_chain_stop", False) or client_error(error) or walked >= MAX_WALKS:
+        raise error
+    bound = bound_of(state)
+    if bound is None:
+        raise error
+    now = _now()
+    rows = returns(router, alias, now, _spent_now())
+    when, precise = earliest(rows)
+    if not precise:
+        if not rows or not rate_limited(error):
+            raise error                                      # a real failure with links left: not capacity
+        when = now + BACKOFF[min(walked - 1, len(BACKOFF) - 1)]
+        if when > bound:
+            raise error
+    elif when > bound:
+        raise LaneOutOfQuota(alias, when)
+    while True:
+        delay = when - _now()
+        if delay > 0:
+            await _sleep(delay + random.uniform(0, JITTER))
+        async with _lane_lock(alias):
+            now = _now()
+            when_now, precise_now = earliest(returns(router, alias, now, _spent_now()))
+            if now + STAGGER > bound:                        # a long queue must not carry a waiter past its bound
+                if precise_now and when_now > now:
+                    raise LaneOutOfQuota(alias, when_now)
+                raise error
+            if not precise_now or when_now <= now:
+                await _sleep(STAGGER)                        # one released waiter per stagger tick
+                return
+            when = when_now
+            if when > bound:
+                raise LaneOutOfQuota(alias, when)
+
+
+def _install():
+    original = Router.acompletion
+
+    async def acompletion(self, model, messages, stream=False, **kwargs):
+        who, state = None, None
+        try:
+            if not stream:
+                meta = kwargs.get("metadata") or kwargs.get("litellm_metadata") or {}
+                who = str(meta.get("user_api_key_alias") or kwargs.get("user_api_key_alias") or "")
+                if waits_allowed(who) and re.sub(r"-fb\d+$", "", str(model)) not in NO_WAIT_LANES:
+                    import chain_deadline
+                    state = chain_deadline.chain_clock(dict(kwargs, model=model), create=True)
+        except Exception:                                    # noqa: BLE001 - no clock, no wait
+            state = None
+        if state is None:
+            return await original(self, model, messages, stream=stream, **kwargs)
+        started, walked = _now(), 0
+        while True:
+            walked += 1
+            try:
+                answer = await original(self, model, messages, stream=stream, **kwargs)
+            except Exception as error:                       # CancelledError is not an Exception: it propagates
+                try:
+                    await _walk_again(self, str(model), error, state, walked)
+                except LaneOutOfQuota as gone:
+                    _say("gave up: %s, %s asked %d time(s) over %.0f s - out of quota until %s"
+                         % (model, who, walked, _now() - started, iso(gone.until)))
+                    raise
+                except Exception:
+                    if walked > 1:
+                        _say("gave up: %s, %s after %.0f s and %d walk(s): %s"
+                             % (model, who, _now() - started, walked, type(error).__name__))
+                    raise
+                continue
+            if walked > 1:
+                _say("waited: %s, %s was answered after %.1f s and %d walk(s)"
+                     % (model, who, _now() - started, walked))
+            return answer
+
+    if not getattr(original, "_rig_lane_wait", False):
+        acompletion._rig_lane_wait = True
+        Router.acompletion = acompletion
+
+
+class LaneWait(CustomLogger):
+    """Registered only so the proxy imports this module; the work is the one Router wrap above."""
+
+
+if Router is not None:
+    _install()
+    _say("loaded: waits are bounded by min(rig_chain deadline, start + %.0f s) - %.0f s"
+         % (CHAIN_SECONDS, MIN_LINK_SECONDS))
+
+handler = LaneWait()
diff --git a/devtools-stacks/litellm/last_chance.py b/devtools-stacks/litellm/last_chance.py
index a814e2a..2625952 100644
--- a/devtools-stacks/litellm/last_chance.py
+++ b/devtools-stacks/litellm/last_chance.py
@@ -251,6 +251,6 @@ def hooked(cfg, module_present, name="last_chance_gate.handler"):
     """Put the gate FIRST in `litellm_settings.callbacks` when its module is installed; True when added.
 
-    First, not last: a request the gate refuses must never reach `rpm_gate`, which would hold it in a
-    queue for up to 30 s before anybody said no.
+    First, not last: a request the gate refuses must be refused before anything else looks at it (it never
+    reaches the router, so `lane_wait` can never hold it) and before the callbacks that edit the payload.
     """
     if not module_present:
diff --git a/devtools-stacks/litellm/last_chance_gate.py b/devtools-stacks/litellm/last_chance_gate.py
index f87deff..327c6ce 100644
--- a/devtools-stacks/litellm/last_chance_gate.py
+++ b/devtools-stacks/litellm/last_chance_gate.py
@@ -19,5 +19,5 @@ thing both processes can already hand to a room, and it carries a money cap of i
 (`max_budget`/`budget_duration`, set by `last-chance-key`).
 
-Fail-closed. Unlike `rpm_gate`, whose failures return the payload untouched, an error inside this hook
+Fail-closed. Unlike `strip_thinking`, whose failures return the payload untouched, an error inside this hook
 REFUSES a `last-chance` request: the lane spends money, and "could not decide" is not a yes. Requests for
 any other lane are passed through whatever happens here.
diff --git a/devtools-stacks/litellm/latency_plan.py b/devtools-stacks/litellm/latency_plan.py
new file mode 100644
index 0000000..50cda3f
--- /dev/null
+++ b/devtools-stacks/litellm/latency_plan.py
@@ -0,0 +1,332 @@
+# -*- coding: utf-8 -*-
+"""What a deployment's own recent latency does to its timeout and its place in a lane - the planner's rules
+(rig-model-2026-10-04-gateway-p3-a-slow-model-gets-more-time-and-a-later-place-never-removal, as rebuilt in
+model-plan by the independent review: the runtime overlay `lane_adapt` was dropped).
+
+Owner's rule: work never stops while models exist, even slow ones; a model that is slow or times out gets more
+time and a later place, and is never removed. Providers are often fast in general and slow under load, so a
+fixed timeout is wrong. These are the pure rules; `model-plan` calls them and owns every write:
+
+  * `--adapt` (every 5 minutes, from quota-replan) reads each deployment's last 30 minutes from the spend log
+    (successful calls: p90 when there are at least MIN_SAMPLES, else the previous value stands; Timeout rows)
+    and sets each chain row's `timeout`:  clamp(max(base, 2 x p90), base, ceiling), each timeout since the last
+    change raising it x1.25 up to the ceiling, MIN_SAMPLES clean successes stepping it back /1.25 toward base.
+    `base` is the row's configured timeout; `ceiling` is the lane's per-call cap, never above the chain budget
+    (240 s, `lead` 900 s) or the room client's 300 s. The final cap at the chain's REMAINING budget is
+    chain_deadline's `_get_timeout`, which runs after the live value is read (live_timeout.py).
+  * a deployment whose p90 is over SLOW_FACTOR x its own 24 h median (and over SLOW_FLOOR seconds), or that
+    timed out twice in 90 minutes (TIMEOUTS_TO_DEMOTE within QUIET), is flagged `slow`; the planner's own slow-route logic (`slow_tail`, `fast_second`)
+    then moves it later among equally fit routes. It returns to its quality position when its p90 is back under
+    CLEAR_FACTOR x median with no timeout for QUIET. Never a removal: a flag is a tie-break, nothing here
+    deletes a row or a link, and a lane's last live link is untouched by construction.
+
+The config row is the state: `litellm_params.timeout` plus `model_info.adapt` {base, at, p90, slow,
+flag_at}. No state file, no second writer of lane order. A row is rewritten only when it changes MATERIALLY: a
+timeout moves by at least MATERIAL (25%) of its value (or snaps to base / the ceiling), a flag flips - and a flag
+flips at most once per REORDER_GAP, because a flag change is the only input that can reorder a lane and so the
+only one that can cost a gateway restart. A timeout-only write never restarts anything (live_timeout.py reads
+the row at call time; litellm-reload counts `timeout` and `model_info.adapt` as soft).
+"""
+import json
+import math
+import os
+import re
+import subprocess
+import time
+
+WINDOW = 1800.0                 # seconds of spend log one planner run reads: "recent"
+MIN_SAMPLES = 5                 # successful calls in the window before a p90 is believed
+GROWTH = 1.25                   # each timeout raises the row's timeout x1.25 (and a decay step divides by it)
+DECAY_AFTER = 5                 # clean successes per decay step
+MATERIAL = 0.25                 # a timeout is rewritten only when it moves by this share of its value
+SLOW_FACTOR = 2.0               # p90 above this x the deployment's own 24 h median: slow
+CLEAR_FACTOR = 1.5              # ... and back under this x median (with no timeout for a window): recovered
+SLOW_FLOOR = 10.0               # a p90 under this many seconds is never "slow", whatever the median says
+MEDIAN_MIN = 20                 # successes in 24 h before a median is believed
+SLOW_MIN_SAMPLES = 10           # calls in the window before a p90 may MARK a deployment slow (the timeout uses 5)
+SLOW_MAX_AGE = 6 * 3600.0       # a mark with no evidence either way is let go after this
+DWELL = 2 * 3600.0              # one deployment's mark does not flip again sooner than this after it last flipped
+# At most one latency-driven change of a deployment's PLACE (a slow flag flipping) per this many seconds. A flag
+# is the only latency input that can reorder a lane, and a reorder is the only one that can cost a gateway
+# restart (litellm-reload sees a changed lane): so this is the "at most one latency-driven reload per 30 minutes".
+REORDER_GAP = 1800.0
+CHAIN_SECONDS = 240.0           # chain_deadline.CHAIN_SECONDS: the room's patience minus margins
+LEAD_SECONDS = 900.0            # chain_deadline.LEAD_SECONDS
+CLIENT_SECONDS = 300.0          # the room client's own timeout (openhands-sdk, `timeout: 300`)
+QUIET = 3 * WINDOW              # no timeout for this long before a slow mark is cleared; the demotion's evidence
+TIMEOUTS_TO_DEMOTE = 2          # timeouts within QUIET that mark a deployment slow (one in 90 minutes is noise)
+TIMEOUT_CLASSES = ("Timeout", "APITimeoutError", "ReadTimeout", "TimeoutError")
+LINK = re.compile(r"-fb\d+$")
+ENV_FILE = os.environ.get("LATENCY_PLAN_ENV", "/etc/litellm/.env")
+
+
+def percentile(values, fraction):
+    """The `fraction` quantile with linear interpolation (PostgreSQL's percentile_cont); None for no values."""
+    data = sorted(float(v) for v in values)
+    if not data:
+        return None
+    where = (len(data) - 1) * fraction
+    low, high = int(math.floor(where)), int(math.ceil(where))
+    return data[low] + (data[high] - data[low]) * (where - low)
+
+
+def ceiling_for(group, tier_timeout=None):
+    """The most a row of `group` may be given: the lane's per-call cap (`lead`'s own tier timeout), never above
+    the lane's chain budget or the room client's limit."""
+    lane = LINK.sub("", str(group or ""))
+    if lane == "lead":
+        return min(LEAD_SECONDS, CLIENT_SECONDS, float(tier_timeout or CLIENT_SECONDS))
+    return min(CHAIN_SECONDS, CLIENT_SECONDS)
+
+
+def material(prev, new):
+    return abs(float(new) - float(prev)) >= MATERIAL * float(prev) - 1e-9
+
+
+def next_timeout(prev, base, ceiling, p90, timeouts, successes):
+    """The timeout a row should have now, before the materiality test.
+
+    prev: its current value; base: its configured value; p90: the window's p90 or None (too few samples: the
+    previous value stands); timeouts: Timeout rows since the last change; successes: clean successes since."""
+    ceiling = max(float(ceiling), float(base))
+    value = float(prev)
+    if timeouts:
+        value = min(ceiling, value * GROWTH ** int(timeouts))
+    elif successes >= DECAY_AFTER:
+        value = max(float(base), value / GROWTH ** (int(successes) // DECAY_AFTER))
+    if p90 is not None:
+        value = max(value, max(float(base), 2.0 * float(p90)))
+    return max(float(base), min(ceiling, value))
+
+
+def slow_verdict(was_slow, p90, samples, median, timeouts_recent, age=0.0, usual=None):
+    """Slow or not, with hysteresis and only on evidence.
+
+    In: p90 over SLOW_FACTOR x the 24 h median (from at least SLOW_MIN_SAMPLES calls - a p90 of five calls is
+    noise) and, where the deployment's own 24 h p90 (`usual`) is known, over that too - a heavy-tailed model
+    (kimi-k3: p90 3.4 x its median) is not "degrading" every time it behaves as usual; its chronic tail is the
+    planner's p95 rule (`slow_tail`) - or TIMEOUTS_TO_DEMOTE timeouts in the last QUIET seconds.
+    Out: positive evidence - p90 known and under CLEAR_FACTOR x median - and no timeout at all in QUIET.
+    No evidence either way (too few calls: a demoted deployment is asked less) keeps the mark, until it is
+    SLOW_MAX_AGE old: then it is let go so the deployment gets a fresh look. Between the two factors it stays
+    as it was - a value that bounces around a threshold does not flap."""
+    ratio_bad = bool(p90 is not None and samples >= SLOW_MIN_SAMPLES and median and p90 >= SLOW_FLOOR
+                     and p90 > SLOW_FACTOR * median and (usual is None or p90 > usual))
+    if timeouts_recent >= TIMEOUTS_TO_DEMOTE or ratio_bad:
+        return True
+    if not was_slow:
+        return False
+    if timeouts_recent:
+        return True
+    if p90 is None:
+        return age < SLOW_MAX_AGE
+    calm = bool(median and p90 < CLEAR_FACTOR * median) or (usual is not None and p90 <= usual)   # as symmetric as entering
+    return not calm
+
+
+def adaptive_rows(cfg):
+    """The rows this module may touch: a chain row with a numeric `timeout`, not a local model."""
+    for row in (cfg or {}).get("model_list") or []:
+        params = (row or {}).get("litellm_params") if isinstance(row, dict) else None
+        if not isinstance(params, dict):
+            continue
+        value = params.get("timeout")
+        if isinstance(value, bool) or not isinstance(value, (int, float)) or value <= 0:
+            continue
+        if str(params.get("model") or "").startswith(("ollama/", "ollama_chat/")):
+            continue
+        yield row
+
+
+def _adapt(row):
+    info = row.get("model_info") if isinstance(row.get("model_info"), dict) else {}
+    found = info.get("adapt")
+    return found if isinstance(found, dict) else {}
+
+
+def flags(cfg):
+    """{litellm model: True} for every deployment the config marks slow: the planner's input to `slow_tail`."""
+    out = {}
+    for row in adaptive_rows(cfg):
+        if _adapt(row).get("slow"):
+            out[str(row["litellm_params"].get("model") or "")] = True
+    return out
+
+
+def last_reorder(cfg):
+    """Epoch of the last latency-driven flag change anywhere in the config (0 when none)."""
+    return max([float(_adapt(row).get("flag_at") or 0) for row in adaptive_rows(cfg)] or [0.0])
+
+
+def _set_adapt(row, **fields):
+    info = row.get("model_info") if isinstance(row.get("model_info"), dict) else {}
+    adapt = dict(_adapt(row))
+    adapt.update(fields)
+    info["adapt"] = adapt
+    row["model_info"] = info
+
+
+def adapt_cfg(cfg, stats, now, tier_timeouts=None):
+    """Apply one run to `cfg` in place. `stats[litellm model]` = {"ok": [(epoch, seconds)], "timeouts": [epoch],
+    "median24": seconds or None, "n24": int}. Returns {"timeouts": [(group, model, old, new)], "flags":
+    [(model, slow)], "held": [model], "changed": bool}."""
+    tier_timeouts = tier_timeouts or {}
+    report = {"timeouts": [], "flags": [], "held": [], "changed": False}
+    by_model = {}
+    for row in adaptive_rows(cfg):
+        by_model.setdefault(str(row["litellm_params"].get("model") or ""), []).append(row)
+    gap_open = now - last_reorder(cfg) >= REORDER_GAP
+    for model, rows in sorted(by_model.items()):
+        found = stats.get(model) or {}
+        recent = [(t, d) for t, d in (found.get("ok") or []) if now - WINDOW <= t <= now]
+        quiet_timeouts = [t for t in (found.get("timeouts") or []) if now - QUIET <= t <= now]
+        recent_timeouts = [t for t in quiet_timeouts if t >= now - WINDOW]
+        p90 = percentile([d for _t, d in recent], 0.90) if len(recent) >= MIN_SAMPLES else None
+        median = found.get("median24") if int(found.get("n24") or 0) >= MEDIAN_MIN else None
+        was_slow = any(_adapt(row).get("slow") for row in rows)
+        flipped = None
+        age = now - max([float(_adapt(row).get("flag_at") or 0) for row in rows])
+        slow = slow_verdict(was_slow, p90, len(recent), median, len(quiet_timeouts), age, found.get("p90_24"))
+        if slow != was_slow:
+            if gap_open and age >= DWELL:            # every flip of one run is one batch: one reorder
+                flipped = slow
+            else:
+                slow = was_slow
+                report["held"].append(model)
+        for row in rows:
+            params, state = row["litellm_params"], _adapt(row)
+            group = str(row.get("model_name") or "")
+            prev = float(params["timeout"])
+            base = float(state.get("base") or prev)
+            since = max(float(state.get("at") or 0), now - WINDOW)
+            new_timeouts = len([t for t in recent_timeouts if t > since])
+            successes = 0 if new_timeouts else len([1 for t, _d in recent if t > since])
+            ceiling = ceiling_for(group, tier_timeouts.get(LINK.sub("", group)))
+            target = int(round(next_timeout(prev, base, ceiling, p90, new_timeouts, successes)))
+            moved = target != int(round(prev)) and (
+                material(prev, target) or target == int(round(base)) or target == int(round(max(ceiling, base))))
+            if moved:
+                params["timeout"] = target
+                report["timeouts"].append((group, model, int(round(prev)), target))
+            if moved or flipped is not None:
+                fields = {"base": int(round(base)), "at": now, "slow": bool(slow)}
+                if p90 is not None:
+                    fields["p90"] = round(p90, 1)
+                if flipped is not None:
+                    fields["flag_at"] = now
+                _set_adapt(row, **fields)
+                report["changed"] = True
+        if flipped is not None:
+            report["flags"].append((model, flipped))
+    return report
+
+
+def snapshot(cfg):
+    """{(model_name, litellm model): (timeout, adapt dict)} of the rows that carry latency state - taken
+    before the planner regenerates its lane rows, so `restore` can carry the state across."""
+    out = {}
+    for row in adaptive_rows(cfg):
+        out[(str(row.get("model_name") or ""), str(row["litellm_params"].get("model") or ""))] = (
+            row["litellm_params"]["timeout"], dict(_adapt(row)))
+    return out
+
+
+def restore(cfg, before):
+    """Give regenerated rows the timeout and state their previous version had. The row's fresh timeout is its
+    new `base`; the carried value is kept inside [base, ceiling]. Returns the number of rows carried."""
+    carried = 0
+    for row in adaptive_rows(cfg):
+        key = (str(row.get("model_name") or ""), str(row["litellm_params"].get("model") or ""))
+        if key not in before:
+            continue
+        timeout, state = before[key]
+        if not state:
+            continue
+        base = float(row["litellm_params"]["timeout"])
+        ceiling = max(ceiling_for(row.get("model_name")), base)
+        row["litellm_params"]["timeout"] = int(round(max(base, min(ceiling, float(timeout)))))
+        _set_adapt(row, **dict(state, base=int(round(base))))
+        carried += 1
+    return carried
+
+
+# --- the spend log ----------------------------------------------------------------------------------------
+
+def database_url(path=None):
+    """DATABASE_URL from the gateway's environment file, or None. Never printed."""
+    try:
+        with open(path or ENV_FILE, encoding="utf-8") as handle:
+            for line in handle:
+                if line.startswith("DATABASE_URL="):
+                    return line.split("=", 1)[1].strip().strip('"').strip("'")
+    except OSError:
+        pass
+    return None
+
+
+# `startTime` is naive UTC (the proxy writes UTC; the database session runs local time), so every window is
+# anchored to `now() at time zone 'UTC'`. Only rows that name a deployment (`model_id`) and a provider route
+# (`model` has a `/`): the log also holds alias rows. A failure row has no usable duration, so successes
+# carry the latency and only Timeout-class failures are counted.
+RECENT_SQL = """
+select coalesce(json_agg(json_build_array(model, extract(epoch from "startTime")::float8,
+       case when status = 'success' then extract(epoch from ("endTime" - "startTime"))::float8 end)), '[]'::json)
+from "LiteLLM_SpendLogs"
+where "startTime" > (now() at time zone 'UTC') - interval '%(seconds)d seconds'
+  and coalesce(model_id, '') <> '' and position('/' in model) > 0
+  and (status = 'success' or (metadata->'error_information'->>'error_class' in (%(classes)s)
+       and coalesce(metadata->'spend_logs_metadata'->>'rig_capped', '') <> 'true'))   -- not a chain-budget cap
+"""
+MEDIAN_SQL = """
+select coalesce(json_object_agg(model, json_build_array(n, med, p90)), '{}'::json) from (
+  select model, count(*) n,
+         percentile_cont(0.5) within group (order by extract(epoch from ("endTime" - "startTime"))) med,
+         percentile_cont(0.9) within group (order by extract(epoch from ("endTime" - "startTime"))) p90
+  from "LiteLLM_SpendLogs"
+  where "startTime" > (now() at time zone 'UTC') - interval '24 hours' and status = 'success'
+    and coalesce(model_id, '') <> '' and position('/' in model) > 0
+  group by 1) t
+"""
+
+
+def _psql(url, sql):
+    # The URL carries the password: it goes to psql through the environment (PG*), never on the command line, where
+    # `ps` would show it to every user of the host.
+    from urllib.parse import unquote, urlparse
+    parts = urlparse(url)
+    env = dict(os.environ)
+    for name, value in (("PGHOST", parts.hostname), ("PGPORT", parts.port), ("PGUSER", unquote(parts.username or "")),
+                        ("PGPASSWORD", unquote(parts.password or "")), ("PGDATABASE", (parts.path or "/").lstrip("/"))):
+        if value:
+            env[name] = str(value)
+    done = subprocess.run(["psql", "-X", "-At", "-c", sql], capture_output=True, text=True, timeout=60, env=env)
+    if done.returncode != 0:
+        raise RuntimeError("psql failed (exit %d)" % done.returncode)       # the message could carry the URL
+    return json.loads(done.stdout.strip() or "null")
+
+
+def build_stats(recent_rows, medians):
+    """stats for `adapt_cfg` from the two queries' rows: [model, epoch, seconds-or-null] and {model: [n, med]}."""
+    stats = {}
+    for model, epoch, seconds in recent_rows or []:
+        row = stats.setdefault(str(model), {"ok": [], "timeouts": [], "median24": None, "n24": 0})
+        if seconds is None:
+            row["timeouts"].append(float(epoch))
+        else:
+            row["ok"].append((float(epoch), float(seconds)))
+    for model, pair in (medians or {}).items():
+        row = stats.setdefault(str(model), {"ok": [], "timeouts": [], "median24": None, "n24": 0})
+        row["n24"], row["median24"] = int(pair[0]), (float(pair[1]) if pair[1] is not None else None)
+        row["p90_24"] = float(pair[2]) if len(pair) > 2 and pair[2] is not None else None
+    return stats
+
+
+def load_stats(url=None, now=None, run=_psql):
+    """The last WINDOW seconds and the 24 h medians from the spend log. Read-only; raises on any failure so the
+    caller leaves the config exactly as it was."""
+    url = url or database_url()
+    if not url:
+        raise RuntimeError("no DATABASE_URL in %s" % ENV_FILE)
+    classes = ", ".join("'%s'" % name for name in TIMEOUT_CLASSES)
+    recent = run(url, RECENT_SQL % {"seconds": int(QUIET) + 60, "classes": classes})
+    return build_stats(recent, run(url, MEDIAN_SQL))
diff --git a/devtools-stacks/litellm/litellm-memory-watch b/devtools-stacks/litellm/litellm-memory-watch
index c535d1c..2f56de4 100644
--- a/devtools-stacks/litellm/litellm-memory-watch
+++ b/devtools-stacks/litellm/litellm-memory-watch
@@ -14,5 +14,5 @@ UTC onward): RSS climbed from ~1.02 GB to ~1.13 GB in 603 s - about 530 MB/h, th
 executor.py`, `max_workers=100`, `max_pending_tasks=10000` - a queued task pins its request/response
 payload until run), a plausible driver that was not conclusively isolated in the time available. No
-callback this rig owns (`rpm_gate.py`, `cooldown_bound.py`, `local_window.py`, `stream_deadline.py`,
+callback this rig owns (`lane_wait.py`, `cooldown_bound.py`, `local_window.py`, `stream_deadline.py`,
 `chain_deadline.py`, `strip_thinking.py`) keeps an unbounded structure - all of their caches, deques and
 reservation maps are either fixed-size or keyed on the small, static set of deployments/lanes.
diff --git a/devtools-stacks/litellm/litellm-reload b/devtools-stacks/litellm/litellm-reload
index bfecbf8..925de4e 100755
--- a/devtools-stacks/litellm/litellm-reload
+++ b/devtools-stacks/litellm/litellm-reload
@@ -52,4 +52,9 @@ def legacy_digest():
 # Which digest `state["hash"]` holds. 1 (absent) is `legacy_digest()`, 2 is `digest()`.
 DIGEST_VERSION = 2
+# What waits for a restart that happens anyway: the rates the planner re-derives.
+SOFT_PARAMS = ("rpm", "tpm")
+# What needs no restart at all, because the running gateway reads it from config.yaml at call time
+# (live_timeout.py): a row's `timeout` and the `model_info.adapt` state `model-plan --adapt` keeps beside it.
+LIVE_PARAMS = ("timeout",)
 # How long a change to nothing but per-deployment `rpm`/`tpm` may wait for a restart that happens anyway.
 SOFT_MAX = int(os.environ.get("RELOAD_SOFT_MAX_SECONDS", "21600"))
@@ -69,9 +74,15 @@ def digest():
         done nothing but rewrite a deny entry already in the policy, and 118 of those ended in a restart.
       * `.env` and the callback modules are read by the proxy and were not hashed at all, so a changed
-        key or `rpm_gate.py` needed `--force`.
+        key or `lane_wait.py` needed `--force`.
 
     So: `config.yaml` parsed (a comment, quoting or key order is not a change), `.env`, and every module
     under /etc/litellm the config names as `module.attr`, with the local modules those import.
 
+    Neither hash covers a row's `timeout` or `model_info.adapt` (rig-model-2026-10-04-gateway-p3):
+    `model-plan --adapt` moves a row's timeout with its deployment's latency every few minutes and the running
+    gateway reads the row from config.yaml at call time (live_timeout.py), so a timeout-only write never needs a
+    restart - not now, not after SOFT_MAX. A latency-driven change of a lane's ORDER is a hard change as before,
+    and `latency_plan` allows at most one per `REORDER_GAP` (30 min).
+
     `soft` is split off `hard`: the per-deployment `rpm`/`tpm` numbers. `model-plan` re-derives them from the
     day's traffic shares on every run (`provider_rate_shares`), so they drift on every write - 13 of 258
@@ -88,6 +99,12 @@ def digest():
         for row in cfg.get("model_list") or []:
             params = row.get("litellm_params") if isinstance(row, dict) else None
-            rates.append({k: params.pop(k) for k in ("rpm", "tpm") if k in params}
+            rates.append({k: params.pop(k) for k in SOFT_PARAMS if k in params}
                          if isinstance(params, dict) else {})
+            if isinstance(params, dict):
+                for name in LIVE_PARAMS:
+                    params.pop(name, None)
+            info = row.get("model_info") if isinstance(row, dict) else None
+            if isinstance(info, dict):
+                info.pop("adapt", None)
         body = json.dumps(cfg, sort_keys=True, default=str).encode("utf-8")
     else:
diff --git a/devtools-stacks/litellm/live_timeout.py b/devtools-stacks/litellm/live_timeout.py
new file mode 100644
index 0000000..7690684
--- /dev/null
+++ b/devtools-stacks/litellm/live_timeout.py
@@ -0,0 +1,67 @@
+# -*- coding: utf-8 -*-
+"""A row's `timeout` is read from the planner's own file at call time, so a changed timeout needs no restart
+(rig-model-2026-10-04-gateway-p3-a-slow-model-gets-more-time-and-a-later-place-never-removal).
+
+`model-plan --adapt` (every 5 minutes, from quota-replan) sets each chain row's `timeout` from what the
+deployment's last 30 minutes of answers took (`latency_plan.py`). The row in /etc/litellm/config.yaml is the
+state - there is no second file - but the running router copied its rows at start, and restarting the gateway
+every time a timeout moves would cut requests in flight. LiteLLM 1.99.0 has no hot update for a row: its
+`/model/update` needs the database store, and `Router.set_model_list` re-registers every deployment (new
+ids, cooldowns forgotten). Since `Router._get_timeout` already runs once per attempt (chain_deadline.py wraps
+it), the cheapest honest in-place path is to look the row up there: `(group, litellm model)` -> `timeout`,
+from config.yaml, re-read when its mtime changes and at most once per `READ_EVERY` seconds.
+
+Fails open: a file that is missing, unreadable or without the row gives None and the row's own in-memory
+value stands. `litellm-reload` treats `timeout` (and `model_info.adapt`) as a soft change, so a timeout-only
+write never causes a restart; a restart that happens anyway loads the same values natively.
+"""
+import os
+import time
+
+CONFIG = os.environ.get("LIVE_TIMEOUT_CONFIG", "/etc/litellm/config.yaml")
+READ_EVERY = float(os.environ.get("LIVE_TIMEOUT_READ_EVERY", "20"))
+
+_index = {}                         # (model_name, litellm model) -> timeout
+_stamp = None                       # (mtime, size) the index was built from
+_checked = 0.0
+
+
+def index_of(config):
+    """{(model_name, litellm model): timeout} from a parsed config; the largest where a row repeats."""
+    out = {}
+    for row in (config or {}).get("model_list") or []:
+        if not isinstance(row, dict):
+            continue
+        params = row.get("litellm_params") or {}
+        value = params.get("timeout")
+        if not isinstance(value, (int, float)) or isinstance(value, bool) or value <= 0:
+            continue
+        key = (str(row.get("model_name") or ""), str(params.get("model") or ""))
+        out[key] = max(float(value), out.get(key, 0.0))
+    return out
+
+
+def _reload():
+    global _index, _stamp
+    stat = os.stat(CONFIG)
+    stamp = (stat.st_mtime, stat.st_size)
+    if stamp == _stamp:
+        return
+    import yaml
+    loader = getattr(yaml, "CSafeLoader", yaml.SafeLoader)
+    with open(CONFIG, encoding="utf-8") as handle:
+        _index = index_of(yaml.load(handle, Loader=loader))       # noqa: S506 - SafeLoader
+    _stamp = stamp
+
+
+def row_timeout(group, model, now=None):
+    """The `timeout` config.yaml gives the row `(group, model)`, or None."""
+    global _checked
+    now = time.time() if now is None else now
+    try:
+        if now - _checked >= READ_EVERY:
+            _checked = now
+            _reload()
+        return _index.get((str(group or ""), str(model or "")))
+    except Exception:                                             # noqa: BLE001 - the row's own value stands
+        return None
diff --git a/devtools-stacks/litellm/llm-stats b/devtools-stacks/litellm/llm-stats
index 2b69623..602ffad 100644
--- a/devtools-stacks/litellm/llm-stats
+++ b/devtools-stacks/litellm/llm-stats
@@ -1,5 +1,60 @@
 #!/bin/bash
 # Per-model usage and latency from LiteLLM's spend log.
-# Usage: llm-stats [hours]   (default 24)
+# Usage: llm-stats [hours]          (default 24)
+#        llm-stats --stall [hours]  the no-stall numbers of the gateway (rig-model-2026-10-04-gateway-p4)
+if [ "${1:-}" = "--stall" ]; then
+  H="${2:-24}"
+  # Three numbers, read-only (spend log, journal). Say "no lines" rather than 0% when the log has none.
+  #  1. caller-visible 429s per hour (the access log - request level) with the `lane_wait:` waited / gave up
+  #     counts; the router's own "No deployments available" line (router.py:6538) is printed only as a
+  #     secondary figure, labelled "per fallback level": litellm writes one per hop, ~3.5 per failed request.
+  #  2. the 429 share per model (prefix and model, NOT custom_llm_provider, which tags gemini/openrouter rows
+  #     as nvidia_nim); any pool over 20% for the window is flagged.
+  #  3. the share of room completions that failed - the same access-log 429 share, per hour, over all
+  #     /chat/completions (a day above 5% outside an all-providers-out event is the trigger of the proposed
+  #     quota_gate hold-off task).
+  journalctl -u litellm --since "-${H}h" --no-pager -o short-iso 2>/dev/null | python3 -c '
+import collections, re, sys
+hours = collections.OrderedDict()
+def row(key):
+    return hours.setdefault(key, collections.Counter())
+ACCESS = re.compile(r"\"POST /chat/completions HTTP/1\.1\" (\d{3})")
+for line in sys.stdin:
+    key = line[:13]
+    found = ACCESS.search(line)
+    if found:
+        row(key)["all"] += 1
+        if found.group(1) == "429":
+            row(key)["429"] += 1
+    elif "lane_wait: waited" in line:
+        row(key)["waited"] += 1
+    elif "lane_wait: gave up" in line:
+        row(key)["gave"] += 1
+    elif "router.py:6538" in line and "No deployments available" in line:
+        row(key)["level"] += 1
+print("-- 1+3. caller-visible 429 per hour (access log) and lane_wait --")
+print("%-14s %8s %6s %7s %8s %9s %s" % ("hour", "posts", "429", "share", "waited", "gave up", "router 6538 (per fallback level)"))
+if not hours:
+    print("   no lines")
+for key, c in hours.items():
+    share = ("%.1f%%" % (100.0 * c["429"] / c["all"])) if c["all"] else "no lines"
+    print("%-14s %8d %6d %7s %8d %9d %d" % (key, c["all"], c["429"], share, c["waited"], c["gave"], c["level"]))
+total, bad = sum(c["all"] for c in hours.values()), sum(c["429"] for c in hours.values())
+print("window: %d completions, %d answered 429 (%s)" % (total, bad, ("%.1f%%" % (100.0 * bad / total)) if total else "no lines"))
+'
+  echo
+  echo "-- 2. 429 share per model, last $H h (prefix and model; > 20% flagged) --"
+  su - postgres -c "psql -d litellm -P pager=off -c \"
+SELECT split_part(model,'/',1) AS prefix, model, count(*) AS attempts,
+       count(*) FILTER (WHERE metadata->'error_information'->>'error_code' = '429') AS n429,
+       round(100.0 * count(*) FILTER (WHERE metadata->'error_information'->>'error_code' = '429') / count(*), 1) AS pct_429,
+       CASE WHEN count(*) >= 20 AND 100.0 * count(*) FILTER (WHERE metadata->'error_information'->>'error_code' = '429') / count(*) > 20
+            THEN '<-- over 20%' ELSE '' END AS flag
+FROM \\\"LiteLLM_SpendLogs\\\"
+WHERE \\\"startTime\\\" > (now() AT TIME ZONE 'UTC') - interval '$H hours' AND position('/' in model) > 0
+GROUP BY 1, 2 HAVING count(*) >= 5 ORDER BY attempts DESC LIMIT 25;
+\""
+  exit 0
+fi
 H="${1:-24}"
 su - postgres -c "psql -d litellm -P pager=off -c \"
diff --git a/devtools-stacks/litellm/model-plan b/devtools-stacks/litellm/model-plan
index 49fe085..e35e155 100644
--- a/devtools-stacks/litellm/model-plan
+++ b/devtools-stacks/litellm/model-plan
@@ -469,5 +469,6 @@ def reliability_of(item):
 #   * a room's LLM client waits 300 s per attempt (openhands-sdk 1.49.3 `timeout` default, read from the
 #     running agent-canvas container); chain_deadline.py gives one request 240 s of that (300 less
-#     rpm_gate's 30 s wait and 30 s of margin), and an agent-lane link is cut at its row's 120 s.
+#     30 s that rpm_gate once held back and 30 s of margin; lane_wait now waits inside that budget), and an
+#     agent-lane link is cut at its row's timeout (120 s base, moved by `--adapt` with the deployment's latency).
 #   * 60 s is half a link timeout and a quarter of the chain: at p95 60 s, 19 steps in 20 hand back at least
 #     180 s of the chain - the standby at its full 120 s timeout plus a 20 s minimum link and margin - so a
@@ -513,5 +514,17 @@ def head_p95_limit(pol):
 def slow_tail(item, pol):
     """How slow real traffic says this route's tail is: 0 inside the head bound (or unknown - too few calls
-    is not evidence of slowness), 1 over it but inside the link timeout, 2 beyond the link timeout."""
+    is not evidence of slowness), 1 over it but inside the link timeout, 2 beyond the link timeout.
+
+    A deployment the live config marks `slow` (`model-plan --adapt`, latency_plan.py: its last 30 minutes' p90 is
+    over twice its own 24 h median, or it timed out) counts as 1 at least: the same tie-break, the same
+    `fast_second`, nothing removed, and it returns to its quality position when the mark is cleared."""
+    return max(_slow_by_p95(item, pol), 1 if ADAPT_SLOW.get(PREFIX.get(item.get("provider"), "") + str(item.get("id") or "")) else 0)
+
+
+# litellm model -> True for each deployment latency_plan marks slow in the live config; loaded by main().
+ADAPT_SLOW = {}
+
+
+def _slow_by_p95(item, pol):
     row = latency_record(item)
     if not row or int(row.get("n") or 0) < LATENCY_MIN_CALLS:
@@ -1210,4 +1223,73 @@ def quota_pauses(now=None):
 
 
+# rig-model-2026-10-04-gateway-p3 >>
+def latency_plan_module():
+    """The latency rules (`latency_plan.py`): beside the live file in /etc/litellm, else beside this script (a
+    checkout). None when it is not installed - then nothing latency-driven happens and nothing breaks."""
+    import importlib.util
+    for base in ("/etc/litellm", os.path.dirname(os.path.abspath(__file__))):
+        path = os.path.join(base, "latency_plan.py")
+        if os.path.isfile(path):
+            try:
+                spec = importlib.util.spec_from_file_location("latency_plan_for_plan", path)
+                module = importlib.util.module_from_spec(spec)
+                spec.loader.exec_module(module)
+                return module
+            except Exception:                                 # noqa: BLE001
+                return None
+    return None
+
+
+# Exit code of `--adapt` when a slow flag moved: a lane order may change, so quota-replan runs the planner once.
+ADAPT_REPLAN = 10
+
+
+def adapt_main(now=None):
+    """`model-plan --adapt`: every 5 minutes (quota-replan). Reads the spend log - no model is called - and moves
+    each chain row's `timeout` and slow flag (latency_plan.py). Writes config.yaml only when something moved
+    materially; a timeout-only write restarts nothing (live_timeout.py, litellm-reload's soft class). Returns
+    ADAPT_REPLAN when a flag moved (the lane order is the planner's: quota-replan runs it once), else 0."""
+    lp = latency_plan_module()
+    if lp is None:
+        print("adapt: latency_plan.py is not installed - nothing to do")
+        return 0
+    lock = hold_the_lock()
+    if lock is None:
+        print("adapt: another planner run holds the lock - nothing to do")
+        return 0
+    import time as _time
+    import yaml
+    now = _time.time() if now is None else now
+    try:
+        stats = lp.load_stats(now=now)
+    except Exception as error:                                # noqa: BLE001 - no evidence, no change
+        print("adapt: the spend log could not be read (%s) - the config is left as it is" % str(error)[:100])
+        return 0
+    cfg = load_yaml(CONFIG)
+    pol = load_yaml(POLICY)
+    tiers = {name: (rule or {}).get("timeout") for name, rule in (pol.get("tiers") or {}).items()
+             if isinstance(rule, dict) and (rule or {}).get("timeout")}
+    tiers[LEAD_LANE] = lead_tier(pol).get("timeout") or tiers.get(LEAD_LANE)
+    report = lp.adapt_cfg(cfg, stats, now, tier_timeouts=tiers)
+    for group, model, old, new in report["timeouts"]:
+        print("   adapt: %s %s timeout %d -> %d s" % (group, model, old, new))
+    for model, slow in report["flags"]:
+        print("   adapt: %s is %s" % (model, "slow - placed later among equally fit routes" if slow
+                                      else "back to normal - returns to its quality position"))
+    for model in report["held"]:
+        print("   adapt: %s would change place but one latency-driven reorder per %d min is the limit"
+              % (model, int(lp.REORDER_GAP // 60)))
+    if not report["changed"]:
+        print("adapt: nothing moved materially (%d deployment(s) read)" % len(stats))
+        return 0
+    text = yaml.safe_dump(cfg, allow_unicode=True, sort_keys=False)
+    yaml.safe_load(text)
+    install_atomically(CONFIG, text)
+    print("adapt: wrote %s in one step (%d timeout(s), %d flag(s))" % (CONFIG, len(report["timeouts"]),
+                                                                       len(report["flags"])))
+    return ADAPT_REPLAN if report["flags"] else 0
+# << rig-model-2026-10-04-gateway-p3
+
+
 def paused_now(pol, today=None):
     """Providers and models currently paused: an exhausted window with a date to come back.
@@ -1485,4 +1567,38 @@ def chain_deadline_hooked(cfg):
 
 
+# rig-model-2026-10-04-gateway-p2 >>
+LANE_WAIT_MODULE = "/etc/litellm/lane_wait.py"
+LANE_WAIT_CALLBACK = "lane_wait.handler"
+RPM_GATE_CALLBACK = "rpm_gate.handler"
+
+
+def lane_wait_hooked(cfg):
+    """List `lane_wait.handler` in litellm_settings.callbacks when the module is installed - in the place of
+    `rpm_gate.handler`, which it replaces (never both: two mechanisms doing one job). Returns True when the
+    list changed. Why: a request whose whole lane is cooling or at its limit waited nowhere and was answered
+    429 (3,125 of 7,950 in the flood night, each one five more attempts from the room's SDK); lane_wait
+    waits for the earliest return inside the room's patience (its docstring)."""
+    if not os.path.exists(LANE_WAIT_MODULE):
+        return False
+    settings = cfg.setdefault("litellm_settings", {}) or {}
+    cfg["litellm_settings"] = settings
+    callbacks = settings.get("callbacks") or []
+    if isinstance(callbacks, str):
+        callbacks = [callbacks]
+    callbacks = list(callbacks)
+    if LANE_WAIT_CALLBACK in callbacks and RPM_GATE_CALLBACK not in callbacks:
+        return False
+    if RPM_GATE_CALLBACK in callbacks:
+        at = callbacks.index(RPM_GATE_CALLBACK)
+        callbacks.pop(at)
+        if LANE_WAIT_CALLBACK not in callbacks:
+            callbacks.insert(at, LANE_WAIT_CALLBACK)
+    else:
+        callbacks.append(LANE_WAIT_CALLBACK)
+    settings["callbacks"] = callbacks
+    return True
+# << rig-model-2026-10-04-gateway-p2
+
+
 # rig-model-2026-10-04-room-lanes-collapsed-to-one-deployment >>
 QUOTA_GATE_MODULE = "/etc/litellm/quota_gate.py"
@@ -3632,9 +3748,11 @@ def per_minute_limits(item, pol):
     """
     short = str(item.get("id") or "").split("/")[-1]
+    # `rpm` is the tighter of the provider's and the model's figure; 0 or absent at a level is no limit
+    # there (`rpm_levels`, `effective_rpm`).
+    rpm = effective_rpm(*rpm_levels(pol, item.get("provider"), item.get("id")))
     # provider-limits >>
     hit = model_limit(pol, {item.get("provider")}, item.get("id"))
     if hit and (hit[2].get("rpm") or hit[2].get("tpm")):
-        return (hit[2].get("tpm") or (pol.get("provider_tpm") or {}).get(item.get("provider")),
-                hit[2].get("rpm") or (pol.get("provider_rpm") or {}).get(item.get("provider")))
+        return hit[2].get("tpm") or (pol.get("provider_tpm") or {}).get(item.get("provider")), rpm
     # << provider-limits
     tpm = None
@@ -3645,11 +3763,4 @@ def per_minute_limits(item, pol):
     if tpm is None:
         tpm = (pol.get("provider_tpm") or {}).get(item.get("provider"))
-    rpm = None
-    for pattern, value in (pol.get("model_rpm") or {}).items():
-        if pattern in short:
-            rpm = value
-            break
-    if rpm is None:
-        rpm = (pol.get("provider_rpm") or {}).get(item.get("provider"))
     # The documented rate is written whole here and divided by `share_account_rates` once the whole
     # `model_list` is known - the account's allowance cannot be divided by looking at one entry.
@@ -3657,4 +3768,49 @@ def per_minute_limits(item, pol):
 
 
+# rig-model-2026-10-04-gateway-rpm-two-levels >>
+def limit_of(value):
+    """A per-minute figure as a positive int. Absent, 0, negative or not a number: None - no limit."""
+    try:
+        number = int(value)
+    except (TypeError, ValueError):
+        return None
+    return number if number > 0 else None
+
+
+def rpm_levels(pol, provider, model_id):
+    """`(provider_level, model_level)` request-per-minute ceilings of one route; None = no limit at that level.
+
+    Two levels, 0 or absent meaning unlimited at both: the provider's (`provider_rpm`, shared by all of that
+    provider's models and lanes) and the model's (`model_limits.<provider>.<model>.rpm`, else `model_rpm`).
+    The effective ceiling is the smaller of the two (`effective_rpm`).
+
+    A provider in `per_model_providers` counts per model (its own headers and quota ids), so its
+    `provider_rpm` is not a shared figure there but each model's DEFAULT: a model's own figure replaces it,
+    0 included (that model is unlimited). Then the first level is None.
+    """
+    per_model = str(provider) in set(str(name) for name in (pol.get("per_model_providers") or ()))
+    provider_level = limit_of((pol.get("provider_rpm") or {}).get(provider))
+    short = str(model_id or "").split("/")[-1]
+    defined, value = False, None
+    hit = model_limit(pol, {provider}, model_id)
+    if hit and "rpm" in hit[2]:
+        defined, value = True, hit[2]["rpm"]
+    else:
+        for pattern, figure in (pol.get("model_rpm") or {}).items():
+            if str(pattern) in short:
+                defined, value = True, figure
+                break
+    model_level = limit_of(value) if defined else None
+    if per_model:
+        return None, (model_level if defined else provider_level)
+    return provider_level, model_level
+
+
+def effective_rpm(provider_level, model_level):
+    """The tighter of the levels that are set; None when neither is."""
+    return min([level for level in (provider_level, model_level) if level is not None], default=None)
+# << rig-model-2026-10-04-gateway-rpm-two-levels
+
+
 # provider-limits >>
 def model_limit(pol, providers, model_id):
@@ -3791,5 +3947,11 @@ def share_account_rates(cfg, pol, plan):
     per_model = set(str(name) for name in (pol.get("per_model_providers") or ()))
 
-    def documented(params):
+    def pools_of(params):
+        """`[((provider, pool), rpm allowance or None, tpm allowance or None)]` this deployment spends from.
+
+        Up to two (rig-model-2026-10-04-gateway-rpm-two-levels): the model's own pool and, for a provider whose
+        limit is shared (not in `per_model_providers`), the provider's pool too - the provider's allowance is
+        one budget across all of its models and lanes, and the deployment gets the smaller of its two shares.
+        """
         # `baskets_of_entry` is the resolver the deny filter already trusts: it knows that two providers
         # share the openrouter/ prefix and that llm7 is openai/ with its own address.
@@ -3797,12 +3959,18 @@ def share_account_rates(cfg, pol, plan):
         model = str(params.get("model") or "")
         hit = model_limit(pol, names, model)
-        if hit and (hit[2].get("rpm") or hit[2].get("tpm")):
+        if hit and ("rpm" in hit[2] or hit[2].get("tpm")):
             provider, pattern, row = hit
-            return (provider, pattern), row.get("rpm") or doc_rpm.get(provider), row.get("tpm") or doc_tpm.get(provider)
+            provider_level, model_level = rpm_levels(pol, provider, model)
+            out = [((provider, pattern), model_level, row.get("tpm") or doc_tpm.get(provider))]
+            if provider_level is not None:
+                out.append(((provider, "*"), provider_level, None))
+            return out
         for name in sorted(names):
             if name in doc_rpm or name in doc_tpm:
-                pool = model.split("/")[-1] if name in per_model else "*"
-                return (name, pool), doc_rpm.get(name), doc_tpm.get(name)
-        return None, None, None
+                provider_level, model_level = rpm_levels(pol, name, model)
+                if name in per_model:
+                    return [((name, model.split("/")[-1]), model_level, doc_tpm.get(name))]
+                return [((name, "*"), provider_level, doc_tpm.get(name))]
+        return []
 
     # {(provider, pool): {consumer: [params, ...]}} - one consumer may hold several deployments (a chain).
@@ -3810,13 +3978,12 @@ def share_account_rates(cfg, pol, plan):
     for item in cfg.get("model_list") or []:
         params = item.get("litellm_params") or {}
-        key, rpm_allowed, tpm_allowed = documented(params)
-        if key is None:
-            continue
         name = str(item.get("model_name") or "")
         who = re.sub(r"-fb\d+$", "", name)
         if who not in lanes:
             who = name
-        fleet.setdefault(key, {}).setdefault(who, []).append(params)
-        allowance_of[key] = (rpm_allowed, tpm_allowed)
+        for key, rpm_allowed, tpm_allowed in pools_of(params):
+            fleet.setdefault(key, {}).setdefault(who, []).append(params)
+            allowance_of[key] = (rpm_allowed, tpm_allowed)
+    shares_of = {}                                  # id(params) -> (params, [rpm share in each of its pools])
 
     for key, consumers in sorted(fleet.items()):
@@ -3853,4 +4020,5 @@ def share_account_rates(cfg, pol, plan):
                     want = max(1, allowance // count, min(allowance, want))
                     params["rpm"] = want
+                    shares_of.setdefault(id(params), (params, []))[1].append(want)
                     shares[who] = want
                 if tpm_allowed and not fixed_tpm:
@@ -3868,4 +4036,8 @@ def share_account_rates(cfg, pol, plan):
                  or "none",
                  ", ".join(on_lanes) or "none"))
+    # A deployment that spends from two pools (its model's and its provider's shared one) is held to the
+    # smaller of its two shares: the effective ceiling is the minimum of the levels.
+    for params, wants in shares_of.values():
+        params["rpm"] = min(wants)
     # << provider-limits
 
@@ -4870,4 +5042,7 @@ def main():
     ap.add_argument("--write", action="store_true",
                     help="WRITE the proposal into the live config.yaml (only together with --apply)")
+    ap.add_argument("--adapt", action="store_true",
+                    help="every 5 minutes: move each row's timeout and slow flag by its deployment's recent "
+                         "latency (spend log only, no model is called); exit 10 when a lane order may change")
     ap.add_argument("--tier", help="one tier only")
     ap.add_argument("--verify", action="store_true",
@@ -4886,4 +5061,7 @@ def main():
     args = ap.parse_args()
 
+    if args.adapt:
+        return adapt_main()
+
     # Before anything that needs the catalogue, the probes or the lock: this reads two files and answers.
     if args.dry_run:
@@ -4936,4 +5114,12 @@ def main():
     pol = load_yaml(POLICY)
     POLICY_CACHE.update(pol)
+    # rig-model-2026-10-04-gateway-p3: the slow marks `--adapt` left on the live rows reach `slow_tail`.
+    lp = latency_plan_module()
+    ADAPT_SLOW.clear()
+    if lp is not None and os.path.exists(CONFIG):
+        try:
+            ADAPT_SLOW.update(lp.flags(load_yaml(CONFIG)))
+        except Exception:                                     # noqa: BLE001 - no marks: the p95 reading stands
+            pass
     tiers = pol.get("tiers") or {}
     if not tiers:
@@ -5375,4 +5561,5 @@ def main():
     cfg = load_yaml(CONFIG)
     before = copy.deepcopy(cfg)
+    latency_before = lp.snapshot(cfg) if lp is not None else {}
     # What has to be removed is not only the primary aliases but their fallbacks: `code-fb1` is not a key of
     # the plan, so every run added a new set and left the previous one. LiteLLM keeps identically named
@@ -5511,4 +5698,10 @@ def main():
 
     cfg["model_list"] = entries
+    # rig-model-2026-10-04-gateway-p3: regenerated lane rows get the timeout and slow mark their previous
+    # version had (the row is the state); a fresh row's own timeout is its base.
+    if lp is not None and latency_before:
+        carried = lp.restore(cfg, latency_before)
+        if carried:
+            print("   latency: %d row(s) carry the timeout and slow mark of their previous version" % carried)
     # A paused basket keeps no deployments: `enabled` decides what is *planned*, and an entry left in
     # `model_list` is still reachable by an alias or by a chain position that predates the pause. Measured:
@@ -5656,4 +5849,7 @@ def main():
         print("   lead_gate.handler added FIRST in litellm_settings.callbacks: only the rig's own single-shot "
               "callers may call the lead lane")
+    if lane_wait_hooked(cfg):                     # rig-model-2026-10-04-gateway-p2
+        print("   %s listed in litellm_settings.callbacks (in the place of rpm_gate): a request whose whole lane "
+              "is out of capacity waits for the earliest return instead of failing at once" % LANE_WAIT_CALLBACK)
     if quota_gate_hooked(cfg):                    # rig-model-2026-10-04-room-lanes-collapsed-to-one-deployment
         print("   %s added to litellm_settings.callbacks: a provider whose daily allowance is spent leaves the "
diff --git a/devtools-stacks/litellm/quota-replan b/devtools-stacks/litellm/quota-replan
index 7f41aba..e66d28c 100755
--- a/devtools-stacks/litellm/quota-replan
+++ b/devtools-stacks/litellm/quota-replan
@@ -9,4 +9,9 @@ stops planning it - and until now it returned only when somebody ran `model-plan
 This timer (quota-replan.timer, every 5 minutes) does that, and says so once.
 
+The same tick runs `model-plan --adapt` (rig-model-2026-10-04-gateway-p3): each chain row's timeout and slow mark
+follow its deployment's last 30 minutes in the spend log - no model is called, a timeout-only write restarts
+nothing. When a slow mark moves (at most once per 30 minutes) the planner runs once so the lane order follows;
+a failed run is asked again after 15 minutes.
+
 What it watches, all read through `quota_gate.spent_now` / `quota_402` (one reader of the state):
 
@@ -51,4 +56,6 @@ RETRY = 15 * 60                       # a failed re-plan is tried again after th
 OTHER_RECHECK = 60 * 60               # a probe that got neither an answer nor a 402 is asked again after this
 PLAN_TIMEOUT = 1500
+ADAPT_REPLAN = 10                     # exit code of `model-plan --adapt` when a slow mark moved: a lane order may change
+ADAPT_TIMEOUT = 180
 # the file whose own timestamp says the counter was read after the reset
 SEEN_IN = {"openrouter": ("openrouter-credits.json", "free_seen"), "cloudflare": ("cloudflare-credits.json", "seen")}
@@ -110,4 +117,20 @@ def run_plan():
 
 
+def run_adapt():
+    """`model-plan --adapt`: timeouts move in place (no restart); True when a slow mark moved, i.e. a lane order
+    may change and the planner should run once. Reads the spend log only; any failure is "nothing moved"."""
+    if not os.path.exists(MODEL_PLAN):
+        return False
+    try:
+        done = subprocess.run([MODEL_PLAN, "--adapt"], timeout=ADAPT_TIMEOUT, capture_output=True, text=True)
+    except Exception as error:                                # noqa: BLE001
+        say("quota-replan: model-plan --adapt could not run: %s" % str(error)[:120])
+        return False
+    for line in (done.stdout or "").splitlines():
+        if line.strip().startswith("adapt:") or line.strip().startswith("adapt"):
+            say("quota-replan: " + line.strip())
+    return done.returncode == ADAPT_REPLAN
+
+
 def pick_model(basket):
     """One model to ask a provider with: the last one that answered, else the first the catalogue lists."""
@@ -217,5 +240,5 @@ def check_due(gate, now, state, probe=None):
 
 
-def tick(now=None, dry=False, probe=None, plan=None):
+def tick(now=None, dry=False, probe=None, plan=None, adapt=None):
     """One pass of the timer. Returns the list of providers a re-plan was run for ([] when none)."""
     now = time.time() if now is None else now
@@ -227,4 +250,16 @@ def tick(now=None, dry=False, probe=None, plan=None):
         if not dry:
             notify(severity, kind, text)
+    # rig-model-2026-10-04-gateway-p3: every tick also moves the rows' timeouts and slow marks by their
+    # deployments' recent latency (spend log only). A moved mark is the one input that can reorder a lane, so
+    # it asks for the planner once - at most once per 30 minutes (latency_plan.REORDER_GAP); a failed run is
+    # asked again after RETRY.
+    moved = False if dry else bool((adapt or run_adapt)())
+    if not dry and (moved or (state.get("adapt_retry_at") and now >= state["adapt_retry_at"])) and not ready:
+        code = (plan or run_plan)()
+        say("quota-replan: a slow mark moved - model-plan --apply --write %s"
+            % ("ran once" if code == 0 else "exited %s, asked again in 15 min" % code))
+        state["adapt_retry_at"] = 0 if code == 0 else now + RETRY
+        write_state(state)
+        return []
     if not ready:
         if not dry:
diff --git a/devtools-stacks/litellm/stream_deadline.py b/devtools-stacks/litellm/stream_deadline.py
index 03a66c7..f484796 100644
--- a/devtools-stacks/litellm/stream_deadline.py
+++ b/devtools-stacks/litellm/stream_deadline.py
@@ -30,4 +30,5 @@ deployment failure, so it does not drive a cooldown - every such call pays the d
 It never refuses a request and never touches one whose deployment declares no `timeout`.
 """
+import os
 import re
 import sys
@@ -39,4 +40,10 @@ from litellm.integrations.custom_logger import CustomLogger
 from litellm.litellm_core_utils.streaming_handler import CustomStreamWrapper
 
+sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
+try:
+    import live_timeout
+except Exception:                                                 # noqa: BLE001 - the rows' own timeouts stand
+    live_timeout = None
+
 _original = CustomStreamWrapper.__anext__
 
@@ -82,4 +89,7 @@ def _deadline_of(wrapper):
         if deployment is not None and LINK.search(str(getattr(deployment, "model_name", "") or "")):
             value = getattr(deployment.litellm_params, "timeout", None)
+            if live_timeout is not None:         # the row as config.yaml has it now (model-plan --adapt)
+                value = live_timeout.row_timeout(getattr(deployment, "model_name", ""),
+                                                 getattr(deployment.litellm_params, "model", "")) or value
             if isinstance(value, (int, float)) and value > 0:
                 seconds = float(value)
'''


def split_diff(text):
    """{repo path: {"new": bool, "hunks": [[(op, line), ...]]}} from a `git diff` (no binary files)."""
    files, current, hunk = {}, None, None
    for line in text.split("\n"):
        if line.startswith("diff --git "):
            current, hunk = {"new": False, "hunks": []}, None
            files[line.split(" b/", 1)[1].strip()] = current
        elif current is None:
            continue
        elif line.startswith("new file mode"):
            current["new"] = True
        elif line.startswith("@@"):
            hunk = []
            current["hunks"].append(hunk)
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


def unpatch_text(src, hunks, path):
    """The reverse of `patch_text` for the rollback: the new text of every hunk becomes its old text again."""
    lines = src.split("\n")
    for hunk in hunks:
        old = [t for op, t in hunk if op in " -"]
        new = [t for op, t in hunk if op in " +"]
        where = find(lines, new)
        if len(where) != 1:
            sys.exit("%s: a hunk to undo was found %d times - the file changed since this install" % (path, len(where)))
        lines[where[0]:where[0] + len(new)] = old
    return "\n".join(lines)


def check(text, real):
    first = text.split("\n", 1)[0]
    if real.endswith(".py") or (first.startswith("#!") and "python" in first):
        ast.parse(text)
    elif first.startswith("#!") and "bash" in first:
        done = subprocess.run(["bash", "-n"], input=text.encode("utf-8"), capture_output=True)
        if done.returncode != 0:
            sys.exit("%s: bash -n refused the new text: %s" % (real, done.stderr.decode("utf-8", "replace")[:200]))


def md5_of(path):
    return hashlib.md5(io.open(path, "rb").read()).hexdigest()


def read(path):
    return io.open(path, encoding="utf-8", newline="").read()


def write(real, text, mode):
    """Write `text` at `real` in one step, after keeping the FIRST backup of what was there."""
    backup = real + ".bak-" + SLUG
    if os.path.exists(real) and not os.path.exists(backup):
        shutil.copy2(real, backup)
    os.makedirs(os.path.dirname(real), exist_ok=True)
    tmp = real + ".tmp-" + SLUG
    io.open(tmp, "w", encoding="utf-8", newline="").write(text)
    if os.path.exists(real):
        shutil.copymode(real, tmp)
    else:
        os.chmod(tmp, mode or 0o644)
    os.replace(tmp, real)
    assert read(real) == text


def config_text(text):
    """config.yaml with `rpm_gate.handler` replaced in place by `lane_wait.handler`: (new text, state)."""
    if CALLBACK_NEW in text and CALLBACK_OLD not in text:
        return text, "done"
    if text.count(CALLBACK_OLD) != 1 or CALLBACK_NEW in text:
        sys.exit("%s: the callbacks list is not what this expects (want exactly one `- rpm_gate.handler` line and no "
                 "`- lane_wait.handler`)" % CONFIG)
    return text.replace(CALLBACK_OLD, CALLBACK_NEW), "applied"


def policy_text(text):
    if text.startswith(POLICY_MARK):
        return text, "done"
    if POLICY_MARK in text:
        sys.exit("%s: the rpm comment block is somewhere other than the top - look before going on" % POLICY)
    return POLICY_HEAD + text, "applied"




PLAN_LOCK = "/run/model-plan.lock"
# `model-plan` runs for up to 1500 s and ends with a gateway reload: this waits that long for it before giving up.
LOCK_WAIT = float(os.environ.get("GATEWAY_NO_STALL_LOCK_WAIT", "1700"))


def hold_the_plan_lock(root):
    """The planner's own lock, held for the whole apply or rollback (and so by no `model-plan` run: they all take it).

    `model-plan` is the only writer of config.yaml and it ends with `litellm-reload`. A run that had read the old callbacks
    list before this script wrote the new one would write it back over the change - and, with a module already gone, the
    proxy would not start. Blocks until the lock is free, or exits after LOCK_WAIT seconds with nothing written."""
    import fcntl
    import time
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


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default="")
    ap.add_argument("--apply", action="store_true", help="write (without it: only say what would happen)")
    ap.add_argument("--rollback", action="store_true", help="undo this install (with --apply)")
    ap.add_argument("--remove-rpm-gate", action="store_true",
                    help="the separate last step, after the restart is verified: delete the now unlisted rpm_gate.py")
    args = ap.parse_args()
    files = split_diff(DIFF)
    missing = sorted((set(PATCHED) | set(NEW)) - set(files))
    if missing:
        sys.exit("the diff does not carry: %s" % ", ".join(missing))
    root = args.root
    lock = hold_the_plan_lock(root) if args.apply else None          # held until this process ends
    if args.remove_rpm_gate:
        return remove_rpm_gate(root, args.apply)
    if args.rollback:
        return rollback(files, root, args.apply)
    plan = []                                           # (real, text or None, state, mode, label), in WRITE order
    # Order is the safety: the new modules and the patched files first, the callbacks line LAST. A gateway restarted
    # between any two writes starts, because config.yaml never names a module that is not on disk. rpm_gate.py is NOT
    # removed here: it is inert once it is not listed, and `--remove-rpm-gate` deletes it after the restart is verified.
    for repo, (live, mode) in sorted(NEW.items()):
        real = root + live
        text = "\n".join(t for op, t in files[repo]["hunks"][0] if op == "+") + "\n"
        if os.path.exists(real):
            if read(real) != text:
                sys.exit("%s exists and is not what this change installs - refusing to overwrite it" % real)
            plan.append((real, text, "done", mode, "created"))
        else:
            plan.append((real, text, "applied", mode, "created"))
    for repo, live in sorted(PATCHED.items()):
        real = root + live
        if not os.path.exists(real):
            sys.exit("%s does not exist - this is not the gateway this change was written for" % real)
        have = md5_of(real)
        print("%s: md5 %s %s" % (real, have, "= origin/main at %s" % BASE if have == BASE_MD5.get(repo)
                                 else "differs from origin/main at %s (the hunks are matched by context below; "
                                      "a miss stops the install)" % BASE))
        text, state = patch_text(read(real), files[repo]["hunks"], real)
        plan.append((real, text, state, None, "patched"))
    for repo, live in sorted(GONE.items()):
        if os.path.exists(root + live) and md5_of(root + live) != BASE_MD5.get(repo):
            sys.exit("%s is not the file at %s: look before going on" % (root + live, BASE))
    for real, maker, label in ((root + POLICY, policy_text, "rpm comment"), (root + CONFIG, config_text, "callbacks")):
        if not os.path.exists(real):
            sys.exit("%s does not exist" % real)
        text, state = maker(read(real))
        plan.append((real, text, state, None, label))
    for real, text, state, _mode, _label in plan:
        if text is not None and state != "done":
            check(text, real)
    for real, text, state, mode, label in plan:
        if state == "done":
            print("%s: already installed" % real)
        elif not args.apply:
            print("%s: would be %s" % (real, label))
        else:
            write(real, text, mode)
            print("%s: %s (first backup %s.bak-%s)" % (real, label, real, SLUG))
    for repo, live in sorted(GONE.items()):
        print("%s: left in place (inert once unlisted); `--remove-rpm-gate --apply` removes it after the restart is verified"
              % (root + live))
    if args.apply:
        print(STEPS)
    else:
        print("\n(nothing was written: add --apply)")


def remove_rpm_gate(root, apply):
    """Delete rpm_gate.py - only when it is exactly the file at BASE and config.yaml no longer lists it."""
    for repo, live in sorted(GONE.items()):
        real = root + live
        if not os.path.exists(real):
            print("%s: already removed" % real)
            continue
        if "rpm_gate.handler" in read(root + CONFIG):
            sys.exit("%s still lists rpm_gate.handler: removing the module would stop the gateway starting" % CONFIG)
        have = md5_of(real)
        if have != BASE_MD5.get(repo):
            sys.exit("%s is not the file at %s (md5 %s): it will not be removed" % (real, BASE, have))
        if not apply:
            print("%s: would be removed (a copy is kept as .bak-%s)" % (real, SLUG))
            continue
        shutil.copy2(real, real + ".bak-" + SLUG)
        os.remove(real)
        print("%s: removed (a copy: %s.bak-%s)" % (real, real, SLUG))


def rollback(files, root, apply):
    steps = [(root + live, "put back from its backup if it was removed") for live in sorted(GONE.values())]
    steps += [(root + CONFIG, "`lane_wait.handler` back to `rpm_gate.handler`"),
              (root + POLICY, "remove the rpm comment block")]
    steps += [(root + live, "restore the backup" if os.path.exists(root + live + ".bak-" + SLUG)
               else "no backup: nothing to undo") for live in sorted(PATCHED.values())]
    steps += [(root + live, "set aside as .rolled-back-" + SLUG) for live, _mode in sorted(NEW.values())]
    for real, what in steps:
        print("%s: %s" % (real, what if apply else "would " + what))
    if not apply:
        print("\n(nothing was changed: add --apply)")
        return
    # The mirror of the install order: what the callbacks line needs is put back BEFORE the line changes, and the new
    # modules are set aside only AFTER nothing names them.
    for repo, live in sorted(GONE.items()):
        real = root + live
        if not os.path.exists(real) and os.path.exists(real + ".bak-" + SLUG):
            shutil.copy2(real + ".bak-" + SLUG, real)
    cfg = read(root + CONFIG)
    if CALLBACK_NEW in cfg:
        write(root + CONFIG, cfg.replace(CALLBACK_NEW, CALLBACK_OLD), None)
    pol = read(root + POLICY)
    if pol.startswith(POLICY_HEAD):
        write(root + POLICY, pol[len(POLICY_HEAD):], None)
    for repo, live in sorted(PATCHED.items()):
        real = root + live
        backup = real + ".bak-" + SLUG
        if os.path.exists(backup):
            shutil.copy2(backup, real)
    for repo, (live, _mode) in sorted(NEW.items()):
        real = root + live
        if os.path.exists(real):
            os.replace(real, real + ".rolled-back-" + SLUG)
    print(ROLLBACK_STEPS)


ROLLBACK_STEPS = """
Rolled back. Next, as root on the gateway:
  1. litellm-reload --force --why "rollback gateway no-stall"
  2. model-plan --apply --write      # drops what `--adapt` wrote after the install (raised timeouts, model_info.adapt, lane
                                     # orders moved by slow marks): the old planner does not know them
"""


if __name__ == "__main__":
    main()
