#!/usr/bin/env python3
"""A spent allowance is a pause, not a dead provider; the probes respect it; a timer re-plans at the return - on
the gateway (LXC 104).

rig-model-2026-09-30-a-spent-allowance-is-planned-as-a-dead-provider. Measured 2026-10-03/04: 2831 `RateLimitError:
OpenrouterException` lines in 30 minutes against a spent OpenRouter `:free` band. The senders were the room
lanes' own `openrouter/free` links (spend log: code/review/reasoning, api_base openrouter.ai, every one a 429),
planned before the band ran out and kept until a model-repair re-plan at 22:58 UTC; the credits file the gate
reads is 15 minutes old at worst. And on 2026-09-30 `model-plan` read Mistral's quota 402 as a permanent ban.

  /etc/litellm/quota_gate.py              + a 429 that names `free-models-per-day` closes OpenRouter at once
                                            (in memory, until the reset header or 00:00 UTC); a provider failing
                                            with HTTP 402 in providers-state.json is out until its return time
                                            (reset file, a month for Mistral asked daily, else 6 h) unless
                                            quota-replan saw it answer; `provider_spent()` for direct callers.
  /usr/local/bin/model-plan               + `quota_pauses`, `quota_gate_module`: a quota 402 is a pause with
                                            "back at / next check", only a 402 that stayed after its return
                                            time (`permanent` in quota-replan.json) is a ban.
  /usr/local/bin/model-probe, model-score,
  /usr/local/bin/model-context-bench,
  /usr/local/lib/free-llm/tool_probe.py   + do not ask a provider the gate knows is spent (a note `skipped: ...`,
                                            stored nowhere, scored against nobody).
  /usr/local/bin/quota-replan             new: the timer's script. Due providers -> ONE `model-plan --apply
  /etc/systemd/system/quota-replan.*        --write` (it reloads litellm), one info notice; `--status` prints
                                            "back at HH:MM / next check HH:MM".

Nothing is enabled, restarted or re-planned here: the steps are printed at the end. /etc/litellm/config.yaml is
NOT touched.

The change is carried as unified diffs against the repo files at the commit before it (`BASE`, origin/main),
applied by exact context: a hunk whose context is not in the live file exits non-zero and writes nothing (the
live file has drifted - look before going on). The live md5 of every patched file is printed against the md5 of
origin/main. Files that do not exist yet are created and never overwritten. Nothing is restarted or enabled here.

Usage:  python3 this.py [--root DIR] [--check]      (--root prefixes every path, for a rehearsal;
                                                     --check only says what would happen)
Idempotent; every touched file gets a .bak-<slug> copy beside it; Python is `ast`-checked before writing.
"""
import argparse
import ast
import hashlib
import io
import os
import shutil
import sys

SLUG = "a-spent-allowance-is-planned-as-a-dead-provider"
BASE = "a606f92"
# repo path -> (live path, mode for a NEW file or None to keep the existing file's)
TARGETS = {
    "devtools-stacks/litellm/model-plan": ("/usr/local/bin/model-plan", None),
    "devtools-stacks/litellm/quota_gate.py": ("/etc/litellm/quota_gate.py", None),
    "devtools-stacks/litellm/tool_probe.py": ("/usr/local/lib/free-llm/tool_probe.py", None),
    "devtools-stacks/litellm/model-probe": ("/usr/local/bin/model-probe", None),
    "devtools-stacks/litellm/model-score": ("/usr/local/bin/model-score", None),
    "devtools-stacks/litellm/model-context-bench": ("/usr/local/bin/model-context-bench", None),
    "devtools-stacks/litellm/quota-replan": ("/usr/local/bin/quota-replan", 0o755),
    "devtools-stacks/litellm/quota-replan.service": ("/etc/systemd/system/quota-replan.service", 0o644),
    "devtools-stacks/litellm/quota-replan.timer": ("/etc/systemd/system/quota-replan.timer", 0o644),
}
# md5 of each patched file at BASE (origin/main when this was written, measured equal to the live files on
# 2026-10-04): what the live file should be before.
BASE_MD5 = {
    "devtools-stacks/litellm/model-plan": "fe28908f1f5a04f28db85313259af8da",
    "devtools-stacks/litellm/quota_gate.py": "cf0733fdfee1bfb21bb85fe63d54c716",
    "devtools-stacks/litellm/tool_probe.py": "48b43734c01689ca53e52895524d6d80",
    "devtools-stacks/litellm/model-probe": "f498a4a727db06f1279c070db489236e",
    "devtools-stacks/litellm/model-score": "08816e2543494c322588672cfe7b840c",
    "devtools-stacks/litellm/model-context-bench": "bce5594b52156b898dea997991974c04",
}
STEPS = """
Installed on the gateway. Nothing is enabled or re-planned yet. Next, as root on the gateway, in this order:

  1. quota-replan --status                        # read-only: what is spent or paused, "back at / next check"
  2. systemctl daemon-reload && systemctl enable --now quota-replan.timer
                                                  # every 5 minutes; silent unless a provider is due back
  3. model-plan --apply                           # preview only: a Mistral 402 now prints "paused until ... back at
                                                  # HH:MM / next check HH:MM" instead of "refusing everything"
  4. the router picks the new quota_gate up at the next litellm reload (the next `model-plan --apply --write`, or
     `litellm-reload "quota_gate: 429 learning"`); then
     journalctl -u litellm --since -2min | grep -E "quota_gate|Traceback"      # no traceback

A due provider triggers ONE `model-plan --apply --write` and one info notice (kind quota-replan-<hour>); a 402 that
stays after its return time raises one warn notice and becomes a ban until the 402 goes.
"""

DIFF = r'''
diff --git a/devtools-stacks/litellm/model-context-bench b/devtools-stacks/litellm/model-context-bench
index 216733d..9aaf5fa 100644
--- a/devtools-stacks/litellm/model-context-bench
+++ b/devtools-stacks/litellm/model-context-bench
@@ -161,6 +161,10 @@ class SampleController extends BaseController
 def ask(url, keyvar, model, prompt, timeout, provider=None):
     # 24 tokens would be enough for "118", but models with mandatory reasoning spend the budget on it
     # and the answer is cut off — then the bench measures the output ceiling, not attention to context.
+    # rig-model-2026-09-30-a-spent-allowance-is-planned-as-a-dead-provider: a spent band is not asked
+    skipped = tool_probe.spent_note(provider or ("openrouter-free" if "openrouter.ai" in str(url) else ""), model)
+    if skipped:
+        return None, 0, skipped
     body = {"model": model, "max_tokens": 400,
             "messages": [{"role": "user", "content": prompt}]}
     headers = {"Content-Type": "application/json", "User-Agent": "context-bench/1.0"}
@@ -236,7 +240,8 @@ def routes_from_config():
 
 
 TRANSIENT = ("429", "rate limit", "quota", "resource exhausted", "timed out", "timeout",
-             "503", "502", "504", "temporarily", "too many requests", "connection")
+             "503", "502", "504", "temporarily", "too many requests", "connection",
+             "skipped:")                      # a spent allowance was not asked: nothing was disproved
 
 
 def transient(note):
diff --git a/devtools-stacks/litellm/model-plan b/devtools-stacks/litellm/model-plan
index 5aa0ba3..7f94a13 100644
--- a/devtools-stacks/litellm/model-plan
+++ b/devtools-stacks/litellm/model-plan
@@ -1143,17 +1143,72 @@ def failing_providers():
     """
     out = {}
     data = load_json_cached(PROVIDER_STATE_FILE) or {}
+    gate = quota_gate_module()
     for name, row in (data.get("providers") or {}).items():
         if not isinstance(row, dict) or row.get("state") != "failing":
             continue
         detail = "%s %s" % (row.get("last_error") or "", row.get("note") or "")
         for code, why in PERMANENT_PROVIDER:
             if code in detail:
-                out[str(row.get("basket") or name)] = "HTTP %s - %s" % (code, why)
+                basket = str(row.get("basket") or name)
+                # rig-model-2026-09-30-a-spent-allowance-is-planned-as-a-dead-provider >>
+                # A 402 is first a spent allowance, which comes back (`quota_pauses`); only one that stayed
+                # after its return time - `quota-replan` records that - is a ban.
+                if code == "402":
+                    if gate is None:
+                        pass                                  # no gate module: the old reading, a ban
+                    elif gate.is_permanent(basket):
+                        why = "payment required: still refused after its return time"
+                    else:
+                        break
+                # << rig-model-2026-09-30-a-spent-allowance-is-planned-as-a-dead-provider
+                out[basket] = "HTTP %s - %s" % (code, why)
                 break
     return out
 
 
+# rig-model-2026-09-30-a-spent-allowance-is-planned-as-a-dead-provider >>
+def quota_gate_module():
+    """The shared reader of spent-allowance state (`quota_gate.py`), or None when it is not installed:
+    beside the live file in /etc/litellm, else beside this script (a checkout). Fail open to the old reading."""
+    import importlib.util
+    for base in ("/etc/litellm", os.path.dirname(os.path.abspath(__file__))):
+        path = os.path.join(base, "quota_gate.py")
+        if os.path.isfile(path):
+            try:
+                spec = importlib.util.spec_from_file_location("quota_gate_for_plan", path)
+                module = importlib.util.module_from_spec(spec)
+                spec.loader.exec_module(module)
+                return module
+            except Exception:                                 # noqa: BLE001
+                return None
+    return None
+
+
+def quota_pauses(now=None):
+    """{basket: rule} for providers that answer 402 because an allowance is spent, shaped like a `paused`
+    row: `reason`, `retry_after` (the UTC date), plus `retry_at` and `next_check` (epoch) and `back_at` /
+    `check_at` (HH:MM UTC) for the panel and the notice. Empty without the gate module."""
+    gate = quota_gate_module()
+    if gate is None:
+        return {}
+    import time as _time
+    out = {}
+    try:
+        pending = gate.quota_402(now)
+    except Exception:                                         # noqa: BLE001
+        return {}
+    for basket, row in pending.items():
+        out[basket] = {
+            "reason": "an allowance is spent (%s); %s" % (row["detail"], row["source"]),
+            "retry_after": _time.strftime("%Y-%m-%d", _time.gmtime(row["retry_at"])),
+            "retry_at": row["retry_at"], "next_check": row["next_check"], "derived": True,
+            "back_at": _time.strftime("%Y-%m-%d %H:%M", _time.gmtime(row["retry_at"])) + " UTC",
+            "check_at": _time.strftime("%Y-%m-%d %H:%M", _time.gmtime(row["next_check"])) + " UTC"}
+    return out
+# << rig-model-2026-09-30-a-spent-allowance-is-planned-as-a-dead-provider
+
+
 def paused_now(pol, today=None):
     """Providers and models currently paused: an exhausted window with a date to come back.
 
@@ -4777,12 +4832,16 @@ def main():
     HEADS_TAKEN = set()
     enabled = set(pol.get("enabled") or [])
     on_pause = paused_now(pol)
+    for basket, rule in quota_pauses().items():       # a quota 402 is a pause with a return time
+        on_pause.setdefault(basket, rule)
     if on_pause:
         # The provider stays in `enabled` so that it is not forgotten; it is removed from the planning.
         for name, rule in sorted(on_pause.items()):
             if name in enabled:
                 print("  paused until %s: %s — %s"
                       % (rule.get("retry_after") or "?", name, rule.get("reason") or "the window is spent"))
+                if rule.get("derived"):
+                    print("    back at %s / next check %s" % (rule["back_at"], rule["check_at"]))
         enabled -= set(on_pause)
 
     # And a provider that is answering every request with a permanent refusal. Measured today: cerebras
diff --git a/devtools-stacks/litellm/model-probe b/devtools-stacks/litellm/model-probe
index 70d81c9..d8046db 100755
--- a/devtools-stacks/litellm/model-probe
+++ b/devtools-stacks/litellm/model-probe
@@ -170,11 +170,36 @@ def load(path, default):
         return default
 
 
+def _spent_note(provider, model):
+    """Why a direct call to this provider must not be made now (its allowance is spent), else "".
+    `quota_gate.py` is the one reader of that state; no module or no verdict is "ask"."""
+    try:
+        import importlib.util
+        for base in ("/etc/litellm", os.path.dirname(os.path.abspath(__file__))):
+            path = os.path.join(base, "quota_gate.py")
+            if os.path.isfile(path):
+                spec = importlib.util.spec_from_file_location("quota_gate_for_probe", path)
+                module = importlib.util.module_from_spec(spec)
+                spec.loader.exec_module(module)
+                hit = module.provider_spent(provider, model)
+                return ("skipped: %s - not asked until %s" % (
+                    hit[1], time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime(hit[0])))) if hit else ""
+    except Exception:                                         # noqa: BLE001
+        pass
+    return ""
+
+
 def probe(provider, model, timeout=30, max_tokens=32):
     """One call. Returns ok/latency/error — never raises, because a dead provider is a result."""
     if provider not in ENDPOINTS:
         return {"ok": False, "error": "unknown service %s" % provider, "latency": 0}
     url, keyvar = ENDPOINTS[provider]
+    # rig-model-2026-09-30-a-spent-allowance-is-planned-as-a-dead-provider: a provider known to be spent is
+    # not asked (the router's quota_gate reads the same state). Not a verdict on the model: `skipped` is set
+    # so probe_cached does not store it and callers read it as "no answer", not "dead".
+    skipped = _spent_note(provider, model)
+    if skipped:
+        return {"ok": False, "skipped": True, "latency": 0, "error": skipped}
     k = key(keyvar)
     if keyvar and not k:
         return {"ok": False, "error": "no key %s" % keyvar, "latency": 0}
@@ -267,6 +292,8 @@ def probe_cached(provider, model, timeout=30, max_age=86400, force=False, store=
         if age < max_age:
             return dict(old, cached=True)
     r = probe(provider, model, timeout=timeout)
+    if r.get("skipped"):
+        return dict(r, cached=False)           # nothing was asked: nothing is stored, the old verdict stays
     # a reasoning model can spend a small budget entirely on thought: that is our fault, not its
     if r.get("empty") and r.get("finish") == "length":
         r = probe(provider, model, timeout=timeout, max_tokens=512)
diff --git a/devtools-stacks/litellm/model-score b/devtools-stacks/litellm/model-score
index ce4b7e0..d21e465 100755
--- a/devtools-stacks/litellm/model-score
+++ b/devtools-stacks/litellm/model-score
@@ -200,11 +200,34 @@ def endpoint_for(provider):
     return _PROBE_ENDPOINTS["table"].get(provider)
 
 
+def _spent_note(provider, model):
+    """Why a direct call to this provider must not be made now (its allowance is spent), else "".
+    `quota_gate.py` is the one reader of that state; no module or no verdict is "ask"."""
+    try:
+        import importlib.util
+        for base in ("/etc/litellm", os.path.dirname(os.path.abspath(__file__))):
+            path = os.path.join(base, "quota_gate.py")
+            if os.path.isfile(path):
+                spec = importlib.util.spec_from_file_location("quota_gate_for_score", path)
+                module = importlib.util.module_from_spec(spec)
+                spec.loader.exec_module(module)
+                hit = module.provider_spent(provider, model)
+                return ("skipped: %s - not asked until %s" % (
+                    hit[1], time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime(hit[0])))) if hit else ""
+    except Exception:                                         # noqa: BLE001
+        pass
+    return ""
+
+
 def ask(provider, model, prompt, timeout, max_tokens=900):
     pair = endpoint_for(provider)
     if not pair:
         return "", 0, "unknown service %s" % provider
     url, keyvar = pair
+    # rig-model-2026-09-30-a-spent-allowance-is-planned-as-a-dead-provider: a spent band is not asked
+    skipped = _spent_note(provider, model)
+    if skipped:
+        return "", 0, skipped
     # Cloudflare bans the default Python-urllib signature with 403 "error code: 1010" —
     # measured against opencode.ai, where the same call from curl returns 200.
     headers = {"Content-Type": "application/json", "User-Agent": "openhands-rig/1.0"}
@@ -375,6 +398,11 @@ def score_model(provider, model, timeout):
     for name, prompt in TASKS:
         answer, ms, err = ask(provider, model, prompt, timeout)
         total_ms += ms
+        if err and err.startswith("skipped:"):
+            # a spent allowance was not asked: nothing was measured, so nothing is scored against the model
+            marks.append("?")
+            notes.append("%s: %s" % (name, err))
+            continue
         if err:
             # A provider error is a failure of the model for our purposes: a task that times out or gets
             # rate-limited produced no answer, and «1 of 1» would read as a perfect score for a model that
diff --git a/devtools-stacks/litellm/quota-replan b/devtools-stacks/litellm/quota-replan
new file mode 100755
index 0000000..7f41aba
--- /dev/null
+++ b/devtools-stacks/litellm/quota-replan
@@ -0,0 +1,296 @@
+#!/usr/bin/env python3
+# -*- coding: utf-8 -*-
+"""Re-plan once when a spent or paused provider is due back (rig-model-2026-09-30-a-spent-allowance-is-planned-
+as-a-dead-provider, item 2).
+
+A provider whose allowance ran out leaves the lanes - the router's `quota_gate` stops asking it, `model-plan`
+stops planning it - and until now it returned only when somebody ran `model-plan --apply --write` by hand
+(2026-10-04: the operator re-planned at 00:14 UTC to bring OpenRouter, reset at 00:00, back to the room lanes).
+This timer (quota-replan.timer, every 5 minutes) does that, and says so once.
+
+What it watches, all read through `quota_gate.spent_now` / `quota_402` (one reader of the state):
+
+  clock     OpenRouter `:free` (free_left 0 until free_reset), Cloudflare (under 10% until reset), a provider
+            paused in providers.yaml with a `retry_after` date: due at that time. Once it has passed and the
+            credits file has been refreshed since (or 20 minutes went by), the counter has reset.
+  probe     a provider failing with HTTP 402 in providers-state.json - a spent allowance (a Mistral month),
+            not a ban: at its return time (reset header or docs, monthly allowances asked daily, unknown ones
+            every 6 h) ONE cheap call through `model-probe`. Answers: it is back. 402 again after the return
+            time: only now is it permanent (`permanent` in quota-replan.json, which `model-plan` reads) and
+            one warn notice says so. Anything else (429, timeout): asked again later.
+
+When at least one provider is back it runs `model-plan --apply --write` ONCE for all of them - model-plan
+installs the chains and reloads litellm by the usual path - then removes them from the waiting list and
+sends one info notice through rig-notify. A failed run keeps them waiting and tries again in 15 minutes.
+
+    quota-replan             the timer's call
+    quota-replan --status    the waiting providers: "back at HH:MM / next check HH:MM"
+    quota-replan --dry-run   say what would be done, do nothing
+
+State: /etc/litellm/quota-replan.json {waiting, permanent, cleared, checked, last_replan}.
+"""
+import argparse
+import fcntl
+import importlib.machinery
+import importlib.util
+import json
+import os
+import subprocess
+import sys
+import time
+
+HERE = os.path.dirname(os.path.abspath(__file__))
+ETC = os.environ.get("QUOTA_REPLAN_DIR", "/etc/litellm")
+STATE_FILE = os.path.join(ETC, "quota-replan.json")
+LOCK_FILE = os.environ.get("QUOTA_REPLAN_LOCK", "/run/quota-replan.lock")
+MODEL_PLAN = os.environ.get("QUOTA_REPLAN_PLAN", "/usr/local/bin/model-plan")
+MODEL_PROBE = os.environ.get("QUOTA_REPLAN_PROBE", "/usr/local/bin/model-probe")
+NOTIFY = "/usr/local/bin/rig-notify"
+GRACE = 20 * 60                       # a credits file not refreshed this long after the reset is believed anyway
+RETRY = 15 * 60                       # a failed re-plan is tried again after this
+OTHER_RECHECK = 60 * 60               # a probe that got neither an answer nor a 402 is asked again after this
+PLAN_TIMEOUT = 1500
+# the file whose own timestamp says the counter was read after the reset
+SEEN_IN = {"openrouter": ("openrouter-credits.json", "free_seen"), "cloudflare": ("cloudflare-credits.json", "seen")}
+
+
+def say(text):
+    print(text, flush=True)
+
+
+def load_gate():
+    """quota_gate.py: beside the live files, else beside this script (a checkout)."""
+    for base in (ETC, HERE):
+        path = os.path.join(base, "quota_gate.py")
+        if os.path.isfile(path):
+            spec = importlib.util.spec_from_file_location("quota_gate_for_replan", path)
+            module = importlib.util.module_from_spec(spec)
+            spec.loader.exec_module(module)
+            return module
+    raise SystemExit("quota-replan: quota_gate.py is not installed (looked in %s and %s)" % (ETC, HERE))
+
+
+def read_json(path, default):
+    try:
+        with open(path, encoding="utf-8") as handle:
+            data = json.load(handle)
+        return data if isinstance(data, type(default)) else default
+    except Exception:                                         # noqa: BLE001
+        return default
+
+
+def write_state(state):
+    tmp = STATE_FILE + ".tmp"
+    with open(tmp, "w", encoding="utf-8") as handle:
+        json.dump(state, handle, ensure_ascii=False, indent=1, sort_keys=True)
+    os.replace(tmp, STATE_FILE)
+
+
+def hhmm(epoch):
+    return time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime(epoch))
+
+
+def notify(severity, kind, text):
+    """One notice through the rig's own path; a refusal is never fatal."""
+    try:
+        subprocess.run([NOTIFY, "--quiet", "--severity", severity, "--kind", kind, "--source", "quota-replan",
+                        "--category", "models", text], check=False, timeout=30)
+    except Exception:                                         # noqa: BLE001
+        pass
+
+
+def run_plan():
+    """`model-plan --apply --write` (it installs the chains and reloads litellm itself). Returns the exit code."""
+    try:
+        done = subprocess.run([MODEL_PLAN, "--apply", "--write"], timeout=PLAN_TIMEOUT)
+        return done.returncode
+    except Exception as error:                                # noqa: BLE001
+        say("quota-replan: model-plan could not run: %s" % str(error)[:120])
+        return 1
+
+
+def pick_model(basket):
+    """One model to ask a provider with: the last one that answered, else the first the catalogue lists."""
+    store = read_json(os.path.join(ETC, "probe.json"), {})
+    answered = sorted(((row.get("ts") or 0, key.split("|", 1)[1]) for key, row in store.items()
+                       if key.startswith(basket + "|") and isinstance(row, dict) and row.get("ok")), reverse=True)
+    if answered:
+        return answered[0][1]
+    catalog = read_json(os.path.join(ETC, "model-catalog.json"), {})
+    for item in ((catalog.get("models") or {}).get(basket) or []):
+        if item.get("id"):
+            return str(item["id"])
+    return ""
+
+
+def probe_provider(basket):
+    """"ok" | "402" | "other" - one cheap call through model-probe. Anything unreadable is "other"."""
+    model = pick_model(basket)
+    if not model:
+        return "other"
+    try:
+        loader = importlib.machinery.SourceFileLoader("model_probe_for_replan", MODEL_PROBE)
+        spec = importlib.util.spec_from_loader("model_probe_for_replan", loader)
+        module = importlib.util.module_from_spec(spec)
+        loader.exec_module(module)
+        result = module.probe(basket, model)
+    except Exception:                                         # noqa: BLE001
+        return "other"
+    if result.get("ok"):
+        return "ok"
+    if "HTTP 402" in str(result.get("error") or ""):
+        return "402"
+    return "other"
+
+
+def register(gate, now, state):
+    """Bring `state["waiting"]` up to date with what is spent or paused right now.
+
+    A row appears when a provider is spent, is refreshed while it stays so, and is dropped without a re-plan
+    when the condition vanished before its time (somebody re-planned by hand, or the file changed).
+    """
+    waiting = state.setdefault("waiting", {})
+    spent = gate.spent_now(now, state=state)
+    quota = gate.quota_402(now, state=state)
+    by_provider = {row["provider"]: (basket, row) for basket, row in quota.items()}
+    for provider, (until, why, _free) in spent.items():
+        entry = waiting.setdefault(provider, {"seen": now})
+        entry.update({"until": until, "next_check": until, "why": why, "kind": "clock", "basket": provider})
+        if provider in by_provider:
+            basket, row = by_provider[provider]
+            entry.update({"kind": "probe", "basket": basket, "next_check": row["next_check"],
+                          "until": row["retry_at"], "source": row["source"]})
+    for provider in [p for p, row in waiting.items() if p not in spent and now < row.get("until", 0)]:
+        say("quota-replan: %s is no longer spent before its time - dropped without a re-plan" % provider)
+        del waiting[provider]
+    return waiting
+
+
+def settled(provider, row, now):
+    """True when the counter of a clock provider has reset and its file knows it (or the grace is over)."""
+    if now < row.get("until", 0):
+        return False
+    name, field = SEEN_IN.get(provider, (None, None))
+    seen = read_json(os.path.join(ETC, name), {}).get(field) if name else None
+    if seen is None:
+        return True                       # a date in providers.yaml: the date is the whole evidence
+    try:
+        if float(seen) >= row["until"]:
+            return True
+    except (TypeError, ValueError):
+        pass
+    return now >= row["until"] + GRACE    # the file has not been re-read since the reset: believe the clock later
+
+
+def check_due(gate, now, state, probe=None):
+    """`(ready, notes)`: the providers to re-plan for now, after one cheap look at each that is due."""
+    probe = probe or probe_provider
+    waiting = state.get("waiting") or {}
+    ready, notes = {}, []
+    for provider, row in sorted(waiting.items()):
+        if now < row.get("next_check", 0):
+            continue
+        if row.get("kind") != "probe":
+            if settled(provider, row, now):
+                ready[provider] = "its counter reset at %s" % hhmm(row["until"])
+            continue
+        basket = row.get("basket") or provider
+        answer = probe(basket)
+        state.setdefault("checked", {})[basket] = now
+        if answer == "ok":
+            state.setdefault("cleared", {})[basket] = now
+            ready[provider] = "it answers again"
+        elif answer == "402" and now >= row.get("until", 0):
+            state.setdefault("permanent", {})[basket] = now
+            ready[provider] = "its 402 stayed after the return time (%s): a ban, not an allowance" % hhmm(row["until"])
+            notes.append(("warning", "quota-replan-permanent-%s" % basket,
+                          "quota-replan: %s still answers HTTP 402 after its return time (%s). That is not a "
+                          "spent allowance but a ban or an unpaid account; model-plan now plans without it "
+                          "until the 402 goes. Fix the account or the key." % (basket, hhmm(row["until"]))))
+        elif answer == "402":
+            # before the return time (a monthly allowance asked daily): still spent. `checked` moves its next
+            # question a day on; `register` recomputes it on the next pass.
+            row["next_check"] = max(row.get("until", 0), now + 3600)
+        else:
+            row["next_check"] = now + OTHER_RECHECK           # no answer either way: ask again later
+    return ready, notes
+
+
+def tick(now=None, dry=False, probe=None, plan=None):
+    """One pass of the timer. Returns the list of providers a re-plan was run for ([] when none)."""
+    now = time.time() if now is None else now
+    gate = load_gate()
+    state = read_json(STATE_FILE, {})
+    register(gate, now, state)
+    ready, notes = check_due(gate, now, state, probe)
+    for severity, kind, text in notes:
+        if not dry:
+            notify(severity, kind, text)
+    if not ready:
+        if not dry:
+            write_state(state)
+        return []
+    say("quota-replan: due back: %s" % "; ".join("%s (%s)" % item for item in sorted(ready.items())))
+    if dry:
+        say("quota-replan: dry run - model-plan --apply --write would run once now")
+        return sorted(ready)
+    code = (plan or run_plan)()
+    if code != 0:
+        for provider in ready:
+            row = state["waiting"].get(provider) or {}
+            row["next_check"] = now + RETRY
+            row["attempts"] = int(row.get("attempts") or 0) + 1
+        if max(int((state["waiting"].get(p) or {}).get("attempts") or 0) for p in ready) == 3:
+            notify("warning", "quota-replan-failed", "quota-replan: model-plan --apply --write failed 3 times "
+                   "running for %s (exit %s); it keeps trying every 15 minutes. Run it by hand and read why."
+                   % (", ".join(sorted(ready)), code))
+        write_state(state)
+        say("quota-replan: model-plan --apply --write exited %s - the providers keep waiting, next try in 15 min"
+            % code)
+        return []
+    for provider in ready:
+        state["waiting"].pop(provider, None)
+    state["last_replan"] = {"at": now, "providers": sorted(ready), "reasons": ready}
+    write_state(state)
+    notify("info", "quota-replan-%d" % int(now // 3600),
+           "quota-replan: %s back (%s). model-plan --apply --write ran once and the chains were installed."
+           % (", ".join(sorted(ready)), "; ".join("%s: %s" % item for item in sorted(ready.items()))))
+    return sorted(ready)
+
+
+def status():
+    gate = load_gate()
+    now = time.time()
+    state = read_json(STATE_FILE, {})
+    register(gate, now, state)
+    rows = state.get("waiting") or {}
+    if not rows:
+        say("nothing spent or paused with a return time")
+    for provider, row in sorted(rows.items()):
+        say("%-12s back at %s / next check %s  (%s: %s)" % (provider, hhmm(row["until"]), hhmm(row["next_check"]),
+                                                            row.get("kind"), row.get("why")))
+    for basket, when in sorted((state.get("permanent") or {}).items()):
+        say("%-12s permanent since %s (a 402 that stayed after its return time)" % (basket, hhmm(when)))
+    return 0
+
+
+def main(argv=None):
+    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
+    parser.add_argument("--status", action="store_true", help="list the waiting providers and exit")
+    parser.add_argument("--dry-run", action="store_true", help="say what would be done, do nothing")
+    args = parser.parse_args(argv)
+    if args.status:
+        return status()
+    os.makedirs(os.path.dirname(LOCK_FILE) or ".", exist_ok=True)
+    with open(LOCK_FILE, "a+") as lock:
+        try:
+            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
+        except OSError:
+            say("quota-replan: another run holds the lock - nothing to do")
+            return 0
+        tick(dry=args.dry_run)
+    return 0
+
+
+if __name__ == "__main__":
+    sys.exit(main())
diff --git a/devtools-stacks/litellm/quota-replan.service b/devtools-stacks/litellm/quota-replan.service
new file mode 100644
index 0000000..e6040cc
--- /dev/null
+++ b/devtools-stacks/litellm/quota-replan.service
@@ -0,0 +1,12 @@
+[Unit]
+Description=Re-plan once when a spent or paused provider is due back
+# rig-model-2026-09-30-a-spent-allowance-is-planned-as-a-dead-provider item 2. Silent unless a provider is due;
+# then one `model-plan --apply --write` (it reloads litellm by the usual path) and one info notice.
+After=litellm.service
+OnFailure=rig-notify@%n.service
+
+[Service]
+Type=oneshot
+ExecStart=/usr/local/bin/quota-replan
+Nice=10
+TimeoutStartSec=1700
diff --git a/devtools-stacks/litellm/quota-replan.timer b/devtools-stacks/litellm/quota-replan.timer
new file mode 100644
index 0000000..f009b8a
--- /dev/null
+++ b/devtools-stacks/litellm/quota-replan.timer
@@ -0,0 +1,10 @@
+[Unit]
+Description=Every 5 minutes: is a spent or paused provider due back? Re-plan once if so
+
+[Timer]
+OnBootSec=4min
+OnUnitActiveSec=5min
+AccuracySec=30s
+
+[Install]
+WantedBy=timers.target
diff --git a/devtools-stacks/litellm/quota_gate.py b/devtools-stacks/litellm/quota_gate.py
index 01aaf0c..c29b146 100644
--- a/devtools-stacks/litellm/quota_gate.py
+++ b/devtools-stacks/litellm/quota_gate.py
@@ -18,13 +18,26 @@ A provider is spent when, and only until its own reset:
     band): out until 00:00 UTC of that date, the moment `model-plan` itself stops treating it as paused.
     A `-free` basket (`openrouter-free`) applies to the free deployments of its provider only.
 
+  * a provider whose `providers-state.json` row is failing with HTTP 402 - a spent allowance (a Mistral
+    month), not a ban (rig-model-2026-09-30-a-spent-allowance-is-planned-as-a-dead-provider): out until its
+    return time (`quota_402`), unless `quota-replan` has since seen it answer. Only a 402 that is still there
+    after the return time is permanent (`permanent` in quota-replan.json); `model-plan` reads the same facts.
+  * openrouter, learned from the 429 itself: a body naming `free-models-per-day` says the band is spent now,
+    whatever the credits file (refreshed every 15 minutes) still claims; out until the reset header, or the next
+    00:00 UTC. Held in memory only - a restart forgets it, which fails open.
+
 Fails open. A file that is missing, unreadable or not what it should be gives no verdict, and a hook that
 raises returns the list it was given: the gate may only ever remove a deployment on positive evidence.
 
+Also `provider_spent(basket, model)` for the scripts that call a provider directly (model-probe, model-score,
+model-context-bench): they asked a spent OpenRouter band the same questions the router did.
+
 One journal line per provider per state change (spent / back), never per request.
 """
+import calendar
 import json
 import os
+import re
 import time
 
 try:
@@ -37,7 +50,15 @@ ETC = os.environ.get("QUOTA_GATE_DIR", "/etc/litellm")
 OPENROUTER_FILE = os.path.join(ETC, "openrouter-credits.json")
 CLOUDFLARE_FILE = os.path.join(ETC, "cloudflare-credits.json")
 POLICY_FILE = os.environ.get("LITELLM_POLICY", os.path.join(ETC, "providers.yaml"))
+PROVIDER_STATE_FILE = os.path.join(ETC, "providers-state.json")
+STATE_FILE = os.path.join(ETC, "quota-replan.json")       # written by quota-replan: permanent / cleared / checked
 CLOUDFLARE_FLOOR = 0.10
+RECHECK_HOURS = 6                      # a 402 whose reset nobody knows is asked again this often
+MONTHLY_RECHECK_HOURS = 24             # a monthly allowance: the billing date is not ours to know, ask daily
+MONTHLY = ("mistral",)                 # baskets whose allowance renews by the calendar month
+SPENT_DAY_RE = re.compile(r"free-models-per-day", re.I)
+RESET_HEADER_RE = re.compile(r'X-RateLimit-Reset"\s*:\s*"?(\d{10,13})', re.I)
+HTTP_402_RE = re.compile(r"\b402\b")
 READ_EVERY = float(os.environ.get("QUOTA_GATE_READ_EVERY", "20"))   # seconds the answer is reused
 
 # LiteLLM prefix of a deployment -> the provider name this file uses (the basket names the policy pauses).
@@ -81,10 +102,109 @@ def _paused(path):
         return {}
 
 
-def spent_now(now=None, openrouter=None, cloudflare=None, policy=None):
+def _month_start_after(epoch):
+    """Epoch of 00:00 UTC on the 1st of the month after the one `epoch` falls in."""
+    stamp = time.gmtime(epoch)
+    year, month = stamp.tm_year, stamp.tm_mon + 1
+    if month == 13:
+        year, month = year + 1, 1
+    return float(calendar.timegm((year, month, 1, 0, 0, 0)))
+
+
+def _next_midnight(epoch):
+    return float((int(epoch) // 86400 + 1) * 86400)
+
+
+def return_time(basket, anchor, now, state=None, openrouter=None, cloudflare=None):
+    """`(retry_at, next_check, source)` of a quota 402 first seen at `anchor` (epoch).
+
+    retry_at is when the allowance comes back by the provider's own clock: OpenRouter's `free_reset` and
+    Cloudflare's `reset` from the credits files, a calendar month for `MONTHLY` baskets, else `anchor` plus
+    `RECHECK_HOURS` (nobody knows). next_check is when `quota-replan` asks one cheap question: the return
+    time, or for a monthly allowance (whose billing date we do not know) at most a day after the last ask.
+    """
+    state = state or {}
+    retry_at, source = None, ""
+    if str(basket).startswith("openrouter"):
+        row = _json(openrouter or OPENROUTER_FILE) or {}
+        reset = _number(row.get("free_reset"))
+        if reset and reset > anchor:
+            retry_at, source = reset, "the :free band resets (openrouter-credits.json)"
+    elif basket == "cloudflare":
+        row = _json(cloudflare or CLOUDFLARE_FILE) or {}
+        reset = _number(row.get("reset"))
+        if reset and reset > anchor:
+            retry_at, source = reset, "the day's allowance resets (cloudflare-credits.json)"
+    if retry_at is None and basket in MONTHLY:
+        retry_at, source = _month_start_after(anchor), "the monthly allowance renews on the 1st (UTC)"
+    if retry_at is None:
+        retry_at, source = anchor + RECHECK_HOURS * 3600, "reset unknown: asked again every %d h" % RECHECK_HOURS
+    next_check = retry_at
+    if basket in MONTHLY and source.startswith("the monthly"):
+        asked = _number((state.get("checked") or {}).get(basket)) or anchor
+        next_check = min(retry_at, max(asked, anchor) + MONTHLY_RECHECK_HOURS * 3600)
+    return retry_at, next_check, source
+
+
+def is_permanent(basket, state=None):
+    """True once `quota-replan` has seen a 402 stay after the return time: only that one is a ban."""
+    state = state if state is not None else (_json(STATE_FILE) or {})
+    return bool((state.get("permanent") or {}).get(str(basket)))
+
+
+def quota_402(now=None, pstate=None, state=None, openrouter=None, cloudflare=None):
+    """{basket: {"retry_at", "next_check", "source", "anchor", "detail", "provider"}} for each provider that
+    `providers-state.json` reports failing with HTTP 402 and whose return time is still ahead.
+
+    A 402 is first a spent allowance (Mistral: a month of tokens; OpenRouter: a balance under zero), which
+    comes back; model-plan used to read every 402 as permanent and dropped 46 Mistral models until somebody
+    re-planned by hand. Left out: a 402 `quota-replan` confirmed permanent, one it saw answer since the failure
+    (`cleared`), and one whose return time has passed (due: the timer's question, not a pause).
+    """
+    now = time.time() if now is None else now
+    data = pstate if pstate is not None else (_json(PROVIDER_STATE_FILE) or {})
+    state = state if state is not None else (_json(STATE_FILE) or {})
+    anchor = _number(data.get("written")) or now
+    out = {}
+    for name, row in (data.get("providers") or {}).items():
+        if not isinstance(row, dict) or row.get("state") != "failing":
+            continue
+        detail = "%s %s" % (row.get("last_error") or "", row.get("note") or "")
+        if not HTTP_402_RE.search(detail):
+            continue
+        basket = str(row.get("basket") or name)
+        if is_permanent(basket, state):
+            continue
+        if (_number((state.get("cleared") or {}).get(basket)) or 0) >= anchor:
+            continue
+        retry_at, next_check, source = return_time(basket, anchor, now, state, openrouter, cloudflare)
+        if now >= retry_at:
+            continue
+        out[basket] = {"retry_at": retry_at, "next_check": next_check, "source": source, "anchor": anchor,
+                       "detail": " ".join(detail.split())[:120], "provider": PREFIX_OF.get(basket, str(name))}
+    return out
+
+
+def learn_429(model, api_base, text, now):
+    """`(provider, until)` when a failed call's text says the OpenRouter day band is spent, else None."""
+    if not SPENT_DAY_RE.search(text or ""):
+        return None
+    if "openrouter" not in ("%s %s" % (model, api_base)).lower():
+        return None
+    match = RESET_HEADER_RE.search(text)
+    until = None
+    if match:
+        raw = float(match.group(1))
+        until = raw / 1000.0 if raw > 1e11 else raw
+    if until is None or until <= now:
+        until = _next_midnight(now)
+    return "openrouter", until
+
+
+def spent_now(now=None, openrouter=None, cloudflare=None, policy=None, pstate=None, state=None):
     """{provider: (until epoch, why, free_only)} for every provider known to be out until its reset.
 
-    The three paths are parameters so a test can point them at a fixture. A reading that cannot be made
+    The paths are parameters so a test can point them at a fixture. A reading that cannot be made
     leaves its provider out of the answer - which is what "fail open" means here.
     """
     now = time.time() if now is None else now
@@ -108,9 +228,38 @@ def spent_now(now=None, openrouter=None, cloudflare=None, policy=None):
         provider = PREFIX_OF.get(basket, basket[:-5] if free_only else basket)
         if provider not in out:
             out[provider] = (until, "paused in providers.yaml (%s)" % basket, free_only)
+    try:
+        pending = quota_402(now, pstate, state, openrouter, cloudflare)
+    except Exception:                                       # noqa: BLE001 - no verdict, nothing removed
+        pending = {}
+    for basket, row in pending.items():
+        provider = PREFIX_OF.get(basket, row["provider"])
+        if provider not in out:
+            out[provider] = (row["retry_at"], "HTTP 402, an allowance spent (%s)" % row["source"], False)
     return out
 
 
+def provider_spent(basket, model="", spent=None, now=None):
+    """`(until epoch, why)` when a direct call to `basket`/`model` would hit a provider known to be spent, else
+    None. For the scripts that talk to a provider without the router (probes, scorers, the context bench):
+    the router's gate cannot reach them, and they asked a spent band the same questions it did.
+    Fails open: no verdict is None.
+    """
+    try:
+        spent = spent if spent is not None else spent_now(now)
+        basket, model = str(basket or ""), str(model or "")
+        provider = PREFIX_OF.get(basket, basket[:-5] if basket.endswith("-free") else basket)
+        hit = spent.get(provider)
+        if not hit:
+            return None
+        free = (basket.endswith("-free") or model.endswith(":free") or model.rsplit("/", 1)[-1] == "free")
+        if hit[2] and not free:
+            return None
+        return hit[0], hit[1]
+    except Exception:                                       # noqa: BLE001
+        return None
+
+
 def provider_of(deployment):
     """(provider, is_free_route) of one router deployment, from its LiteLLM params."""
     params = (deployment or {}).get("litellm_params") or {}
@@ -140,6 +289,22 @@ class QuotaGate(CustomLogger):
         self._read_at = 0.0
         self._spent = {}
         self._said = {}                                      # provider -> True while it was last said spent
+        self._learned = {}                                   # provider -> (until, why, free_only) from a 429 body
+
+    async def async_log_failure_event(self, kwargs, response_obj, start_time, end_time):
+        """A 429 that says the OpenRouter day band is spent closes it at once, without waiting for the
+        credits file (15 minutes old at worst - the band went from 779 left to 0 between two reads)."""
+        try:
+            kwargs = kwargs or {}
+            params = kwargs.get("litellm_params") or {}
+            text = "%s %s" % (kwargs.get("exception") or "", kwargs.get("traceback_exception") or "")
+            found = learn_429(str(kwargs.get("model") or params.get("model") or ""),
+                              str(params.get("api_base") or kwargs.get("api_base") or ""), text, time.time())
+            if found:
+                self._learned[found[0]] = (found[1], "a 429 said the day's band is spent", True)
+                self._read_at = 0.0                          # the next request re-reads and says so once
+        except Exception:                                   # noqa: BLE001 - learning is a bonus
+            pass
 
     def _verdict(self):
         now = time.time()
@@ -149,6 +314,10 @@ class QuotaGate(CustomLogger):
                 self._spent = spent_now(now)
             except Exception:                               # noqa: BLE001 - no verdict, nothing filtered
                 self._spent = {}
+            for provider in [p for p, row in self._learned.items() if row[0] <= now]:
+                del self._learned[provider]
+            for provider, row in self._learned.items():
+                self._spent.setdefault(provider, row)
             for provider, (until, why, _free) in self._spent.items():
                 if not self._said.get(provider):
                     self._said[provider] = True
diff --git a/devtools-stacks/litellm/tool_probe.py b/devtools-stacks/litellm/tool_probe.py
index b0bc6e6..d559198 100644
--- a/devtools-stacks/litellm/tool_probe.py
+++ b/devtools-stacks/litellm/tool_probe.py
@@ -442,6 +442,30 @@ def proxy_attempt(address, model_label=None, forced=False, system=SYSTEM_NUDGE,
     return ok, note, served
 
 
+# rig-model-2026-09-30-a-spent-allowance-is-planned-as-a-dead-provider >>
+def spent_note(provider, model):
+    """A one-line reason when a direct call to this provider would hit one known to be spent (OpenRouter
+    `:free` while free_left is 0 before free_reset, a Mistral 402 allowance, Cloudflare under 10%), else "".
+    Reads the same state as the router's `quota_gate`; an unreadable file is no verdict (fails open)."""
+    try:
+        import importlib.util
+        for base in ("/etc/litellm", os.path.dirname(os.path.abspath(__file__))):
+            path = os.path.join(base, "quota_gate.py")
+            if os.path.isfile(path):
+                spec = importlib.util.spec_from_file_location("quota_gate_for_probe", path)
+                module = importlib.util.module_from_spec(spec)
+                spec.loader.exec_module(module)
+                hit = module.provider_spent(provider, model)
+                if hit:
+                    return "skipped: %s - not asked until %s" % (
+                        hit[1], time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime(hit[0])))
+                return ""
+    except Exception:                                                # noqa: BLE001
+        pass
+    return ""
+# << rig-model-2026-09-30-a-spent-allowance-is-planned-as-a-dead-provider
+
+
 def direct_attempt(url, keyvar, model, forced=False, system=SYSTEM_NUDGE, filler="",
                    max_tokens=300, timeout=90, provider=None):
     """(ok, note) straight at the provider - the second verdict, `tools_ok_direct`.
@@ -450,6 +474,11 @@ def direct_attempt(url, keyvar, model, forced=False, system=SYSTEM_NUDGE, filler
     `record_probe_spend` only - it changes nothing about the request itself. Optional and best-effort: a
     caller with no provider name to give still gets a verdict, it is simply not counted in the ledger.
     """
+    # rig-model-2026-09-30-a-spent-allowance-is-planned-as-a-dead-provider >>
+    skipped = spent_note(provider or ("openrouter-free" if "openrouter.ai" in str(url) else ""), model)
+    if skipped:
+        return None, skipped                       # no verdict: nothing was asked, nothing is learned
+    # << rig-model-2026-09-30-a-spent-allowance-is-planned-as-a-dead-provider
     if "generativelanguage.googleapis.com" in str(url):
         return _google_direct(model, forced=forced, system=system, timeout=timeout, provider=provider)
     messages = []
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


def check(text, real):
    first = text.split("\n", 1)[0]
    if real.endswith(".py") or first.startswith("#!") and "python" in first:
        ast.parse(text)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default="")
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()
    files = split_diff(DIFF)
    missing = sorted(set(TARGETS) - set(files))
    if missing:
        sys.exit("the diff does not carry: %s" % ", ".join(missing))
    plan = []
    for repo, (live, mode) in sorted(TARGETS.items()):
        real = args.root + live
        spec = files[repo]
        if spec["new"]:
            text = "\n".join(t for op, t in spec["hunks"][0] if op == "+") + "\n"
            if os.path.exists(real):
                have = io.open(real, encoding="utf-8").read()
                if have != text:
                    sys.exit("%s exists and is not what this change installs - refusing to overwrite it" % real)
                plan.append((real, have, "done", mode, True))
            else:
                plan.append((real, text, "applied", mode, True))
        else:
            src = io.open(real, encoding="utf-8").read()
            live_md5 = hashlib.md5(io.open(real, "rb").read()).hexdigest()
            print("%s: md5 %s %s" % (real, live_md5, "= origin/main at %s" % BASE if live_md5 == BASE_MD5.get(repo)
                                     else "differs from origin/main at %s (the hunks are matched by context "
                                          "below; a miss stops the install)" % BASE))
            text, state = patch_text(src, spec["hunks"], real)
            plan.append((real, text, state, mode, False))
        check(plan[-1][1], real)
    for real, text, state, mode, new in plan:
        if state == "done":
            print("%s: already installed" % real)
            continue
        if args.check:
            print("%s: would be %s" % (real, "created" if new else "patched"))
            continue
        if os.path.exists(real):
            shutil.copy2(real, real + ".bak-" + SLUG)
        os.makedirs(os.path.dirname(real), exist_ok=True)
        tmp = real + ".tmp-" + SLUG
        io.open(tmp, "w", encoding="utf-8", newline="\n").write(text)
        if os.path.exists(real):
            shutil.copymode(real, tmp)
        else:
            os.chmod(tmp, mode or 0o644)
        os.replace(tmp, real)
        assert io.open(real, encoding="utf-8").read() == text
        print("%s: %s" % (real, "created" if new else "patched (backup %s.bak-%s)" % (real, SLUG)))
    if not args.check:
        print(STEPS)


if __name__ == "__main__":
    main()
