#!/usr/bin/env python3
"""A tool call with no thought signature no longer kills a room (LXC 104): strip_thinking learns, from the deployment's own 400, which
models want one back, and sends them the placeholder Google documents. Room 461f2e75 (foundation-i18n-15) and others errored on a
non-retryable 400 "Function call is missing a thought_signature in functionCall parts": in 7 days 37 such errors, on two deployments
(gemini-flash-lite-latest, gemini-robotics-er-2-preview), all on 2026-10-04. LiteLLM 1.99.0 sends the placeholder only where
`"gemini-3" in model`; these two are signing models under other names. Measured with three real calls: the same history answered 400
without the placeholder and answered normally with it on both deployments.

The rule is evidence, not a name: the first 400 of that class from a deployment is kept in /etc/litellm/continuation-signatures.json, and from
then on every unsigned assistant tool call in that deployment's history gets the placeholder (a real signature is never replaced). A
deployment that refuses even the placeholder is marked `placeholder_rejected` in the same file. This script seeds the file with the two
deployments measured above, once, and only when the file is absent - the proxy owns it afterwards.

Patches only the files listed in FILES, each as a unified diff against origin/main at BASE applied by exact context. A file is touched
only when its live md5 is exactly the 'from' md5 (the live file, equal to origin/main at BASE - measured on the gateway (LXC 104) on 2026-10-04);
the 'to' md5 means "already installed"; anything else is drift and NOTHING is written. The patched text must come out with the 'to' md5 (the
repo's file) before it is written. A first backup `.bak-thought-signature-gateway` is kept beside the file; --rollback restores it and removes
the seed file when the proxy has not changed it since. Writes only with --apply (the planner's lock, /run/model-plan.lock, is held for the
whole run: strip_thinking is loaded by the proxy and a planner run ends with a reload). Nothing is restarted here: the steps are printed at the end.

Usage:  python3 this.py [--root DIR] [--apply] | --rollback [--apply]
"""
import argparse
import ast
import hashlib
import io
import json
import os
import shutil
import sys
import time

SLUG = "thought-signature-gateway"
BASE = "edc5fe2"
# repo path -> (live path, md5 'from' = the live file now, None for a NEW file, md5 'to' = the repo's file after this change, python?)
FILES = {
    'devtools-stacks/litellm/strip_thinking.py': ('/etc/litellm/strip_thinking.py', 'b5a9b1f61accdd4048ddd82462528f11', 'ebc1df60d388514ea1696de29bff10fa', True),
}
# live path -> {md5 of a live file that is a known EARLIER state: the message that says what to install first}
PREREQ = {}
PLAN_LOCK = "/run/model-plan.lock"
LOCK_WAIT = float(os.environ.get("THOUGHT_SIGNATURE_LOCK_WAIT", "1700"))   # a model-plan run takes up to 1500 s
USE_LOCK = True
# The evidence store the proxy keeps: seeded once with what the spend log measured (7 days to 2026-10-04: errors per deployment).
STORE = "/etc/litellm/continuation-signatures.json"
SEED = {"gemini-flash-lite-latest": 12, "gemini-robotics-er-2-preview": 25}
SEED_NOTE = "seeded by rig/thought-signature-400-gateway.py from LiteLLM_SpendLogs, 2026-10-04"

STEPS = """
Installed (under /run/model-plan.lock). Nothing is restarted yet. As root on the gateway:
  1. litellm-reload --why "strip_thinking signs tool calls for deployments that answered 400 for a missing thought signature"
       (waits for the drain, at most about 64 s)
  2. journalctl -u litellm --since "-3min" --no-pager | grep -E "strip_thinking|Traceback|ERROR" | tail
       want: no traceback;  curl -s -o /dev/null -w "%{http_code}\\n" http://127.0.0.1:4000/health/liveliness   # 200
  3. python3 -c 'import json; print(json.load(open("/etc/litellm/continuation-signatures.json"))["models"].keys())'
       want: the two seeded deployments (and any the proxy has learned since).
  4. over the next hours:  journalctl -u litellm --since "-1h" | grep -E "signed with the placeholder|missing a thought signature"
       want: "signed with the placeholder" lines for the seeded deployments and no new 400 for them;
       a deployment named with ", the placeholder was refused too" is unfit for multi-turn tool lanes (its row says placeholder_rejected).
  5. the count of the error class stops growing:  journalctl -u litellm --since "-1h" --no-pager | grep -c "missing a thought_signature"
Rollback:  python3 this.py --rollback --apply   then the same litellm-reload.
"""
ROLLBACK_STEPS = """
Rolled back. Next, as root on the gateway:  litellm-reload --why "rollback strip_thinking thought signature"
"""

DIFF = r'''diff --git a/devtools-stacks/litellm/strip_thinking.py b/devtools-stacks/litellm/strip_thinking.py
index 7e722f97..5442a582 100644
--- a/devtools-stacks/litellm/strip_thinking.py
+++ b/devtools-stacks/litellm/strip_thinking.py
@@ -35,12 +35,23 @@ removed source and the reasoning behind keeping or discarding it: `/usr/local/bi
 strip-thinking-gemini-flatten.py` (+ `.why`) on this host, and
 `docs/TASKS/done/rig-model-25-strip-thinking-half-is-dead-code.md` in the `free-llm` repo.
 """
+import io
 import json
+import os
 import re
+import time
 
-import litellm                                              # noqa: F401  (потрібен для реєстрації колбека)
+import litellm                                             # noqa: F401  (потрібен для реєстрації колбека)
 from litellm.integrations.custom_logger import CustomLogger
 
+import sys
+for _base in (os.path.dirname(os.path.abspath(__file__)), "/etc/litellm"):
+    if os.path.isfile(os.path.join(_base, "gateway_store.py")):
+        if _base not in sys.path:
+            sys.path.insert(0, _base)
+        break
+import gateway_store as gs                                     # noqa: E402  (the one door to the signature store: read, lock, atomic write)
+
 MIN_OUT = 16384
 
 
@@ -126,6 +137,64 @@ def _clean_deepseek_markup(text):
         return text
     return DEEPSEEK_MARKUP_RE.sub("", text)
 
+
+# A model that signs its thinking wants the signature of each tool call it made sent back with the next turn, or it answers 400
+# "Function call is missing a thought_signature". LiteLLM sends the signature back when the history carries it (in the tool call's
+# provider_specific_fields, or after `__thought__` in its id) and otherwise sends a documented placeholder - but only for the model names
+# its own `_is_gemini_3_or_newer` knows (`"gemini-3" in model`). A history that came from another model, or from a client that rewrote the
+# tool call ids, reaches a signing model under any other name (an alias like `-latest`, a robotics or other preview) with nothing to send, and
+# the room dies on a non-retryable 400 (measured 2026-10-04, 7 days: 2 deployments, 37 errors, room 461f2e75 and others).
+# So the rule is not a name. The first 400 of that class from a deployment is the evidence: it is kept in SIGNATURE_FILE, and from then on
+# every assistant tool call that carries no signature gets the placeholder in `provider_specific_fields`, which LiteLLM turns into the
+# part's `thoughtSignature`. A real signature is never touched. A deployment that rejects even the placeholder is marked, and left alone.
+SIGNATURE_FILE = gs.store_path("continuation-signatures")
+SIGNATURE_ERROR_RE = re.compile(r"(?:missing|without|no)\b[^.\n]{0,24}thought[_ ]?signature", re.I)
+SIGNATURE_SEPARATOR = "__thought__"                          # LiteLLM embeds the signature in the tool call id after this
+PLACEHOLDER_SIGNATURE = "c2tpcF90aG91Z2h0X3NpZ25hdHVyZV92YWxpZGF0b3I="   # base64("skip_thought_signature_validator"), Google's documented one
+
+
+def _deployment_key(model):
+    """A deployment's name without its provider path: the last segment (`gemini/x` and `x` are one model)."""
+    return str(model or "").rsplit("/", 1)[-1]
+
+
+def _fresh_signature_store():
+    return {"version": 1, "models": {}}
+
+
+def _read_signature_store():
+    data = gs.read_json(SIGNATURE_FILE)                       # no file: nothing learned yet
+    if isinstance(data, dict) and isinstance(data.get("models"), dict):
+        return data
+    return _fresh_signature_store()
+
+
+def _call_signature(call):
+    """The signature a tool call (dict) already carries, wherever LiteLLM looks for it, else None."""
+    for holder in (call, call.get("function") if isinstance(call.get("function"), dict) else None):
+        fields = (holder or {}).get("provider_specific_fields")
+        if isinstance(fields, dict) and fields.get("thought_signature"):
+            return fields["thought_signature"]
+    if SIGNATURE_SEPARATOR in str(call.get("id") or ""):
+        return str(call["id"]).split(SIGNATURE_SEPARATOR, 1)[1]
+    return None
+
+
+def _sign_unsigned_calls(messages):
+    """Copy of `messages` in which the first tool call of every assistant turn that carries no signature gets the placeholder
+    (a parallel batch is signed once, on its first call). Returns (new messages, number of turns signed)."""
+    out, signed = [], 0
+    for message in messages:
+        calls = message.get("tool_calls") if isinstance(message, dict) and message.get("role") == "assistant" else None
+        if isinstance(calls, list) and calls and isinstance(calls[0], dict) and not _call_signature(calls[0]):
+            first = dict(calls[0])
+            first["provider_specific_fields"] = dict(first.get("provider_specific_fields") or {},
+                                                     thought_signature=PLACEHOLDER_SIGNATURE)
+            message = dict(message, tool_calls=[first] + list(calls[1:]))
+            signed += 1
+        out.append(message)
+    return out, signed
+
 # Стеля виходу й міркування виправляються на льоту, а не в конфізі, бо значення клієнта перебиває
 # будь-яке типове - і це виміряно, а не припущено (2026-09-12, 1.99.0): `cheap` несе в `litellm_params`
 # `max_tokens: 4096`, а запит із `max_tokens: 8` повернувся з `finish_reason=length` і
@@ -261,6 +330,66 @@ class StripThinking(CustomLogger):
                   % (model, fixed))
         return kwargs
 
+    def _signature_row(self, model):
+        """What the store says about this deployment, or None. The file is re-read when it changes, not per request."""
+        try:
+            stamp = (SIGNATURE_FILE, os.stat(SIGNATURE_FILE).st_mtime)
+        except OSError:
+            stamp = (SIGNATURE_FILE, None)
+        if stamp != getattr(self, "_signature_stamp", None) or not hasattr(self, "_signature_store"):
+            self._signature_stamp, self._signature_store = stamp, _read_signature_store()
+        return self._signature_store["models"].get(_deployment_key(model))
+
+    def _continue_signatures(self, kwargs, model):
+        """Give an unsigned tool call in the history the placeholder signature, for a deployment that has answered 400 for the want
+        of one. Returns the same kwargs."""
+        row = self._signature_row(model)
+        messages = (kwargs or {}).get("messages")
+        if not row or row.get("placeholder_rejected") or not isinstance(messages, list):
+            return kwargs
+        messages, signed = _sign_unsigned_calls(messages)
+        if signed:
+            kwargs["messages"] = messages
+            print("strip_thinking: %s - %d tool call(s) of the history signed with the placeholder" % (model, signed))
+        return kwargs
+
+    async def async_log_failure_event(self, kwargs, response_obj, start_time, end_time):
+        """The evidence: a deployment's 400 that names a missing thought signature. Kept per deployment in SIGNATURE_FILE; one that
+        answers it again with the placeholder already in the history is marked `placeholder_rejected` (the placeholder is not enough
+        for it: it does not belong on the multi-turn tool lanes)."""
+        try:
+            text = "%s %s" % (kwargs.get("exception"), kwargs.get("traceback_exception") or "")
+            if not SIGNATURE_ERROR_RE.search(text):
+                return
+            key = _deployment_key(kwargs.get("model"))
+            if not key:
+                return
+            sent = json.dumps(kwargs.get("messages") or [], default=str)
+            seen = {}
+
+            def learn(store):
+                if not isinstance(store, dict) or not isinstance(store.get("models"), dict):
+                    store = _fresh_signature_store()
+                row = store["models"].setdefault(key, {"first_seen": round(time.time(), 1), "count": 0})
+                row["count"] = int(row.get("count") or 0) + 1
+                row["last_seen"] = round(time.time(), 1)
+                row["error"] = text.strip()[:200]
+                if PLACEHOLDER_SIGNATURE in sent:
+                    row["placeholder_rejected"] = True
+                seen["store"], seen["row"] = store, row
+                return store
+            try:                                           # locked read-modify-write; what the host refuses is learned again by the next 400
+                gs.update_json(SIGNATURE_FILE, learn, _fresh_signature_store, wait=3.0)
+            except OSError:
+                seen.setdefault("row", {"count": 1})
+            row = seen["row"]
+            if "store" in seen:
+                self._signature_store, self._signature_stamp = seen["store"], None
+            print("strip_thinking: %s - 400 for a missing thought signature (%d so far)%s"
+                  % (key, row["count"], ", the placeholder was refused too" if row.get("placeholder_rejected") else ""))
+        except Exception:                                    # noqa: BLE001 - the request is already over; the hook may only fail quietly
+            return
+
     async def async_pre_call_deployment_hook(self, kwargs, call_type):
         """Деплойментний гачок: `kwargs["model"]` тут - вже обране розгортання
         (`nvidia_nim/nvidia/nemotron-3-ultra-550b-a55b`), не аліас лінії - саме те, що потрібно, щоб
@@ -269,6 +398,7 @@ class StripThinking(CustomLogger):
             model = (kwargs or {}).get("model")
             kwargs = self._with_cache_key(kwargs, model)
             kwargs = self._repair_empty_turns(kwargs, model)
+            kwargs = self._continue_signatures(kwargs, model)
             if not self._needs_thinking_off(model):
                 return kwargs
             extra = dict((kwargs or {}).get("extra_body") or {})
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
            hunk.append((" ", ""))
        elif hunk is not None and line[:1] in (" ", "-", "+"):
            hunk.append((line[0], line[1:]))
    return files


def find(lines, block):
    n = len(block)
    return [i for i in range(len(lines) - n + 1) if lines[i:i + n] == block]


def sides(hunk):
    return [t for op, t in hunk if op in " -"], [t for op, t in hunk if op in " +"]


def patch_text(src, hunks, path):
    """The patched text; exits on a context that is not found exactly once."""
    lines = src.split("\n")
    for hunk in hunks:
        old, new = sides(hunk)
        where = find(lines, old)
        if len(where) != 1:
            sys.exit("%s: a hunk's context was found %d times (the live file is not origin/main at %s): %r"
                     % (path, len(where), BASE, old[:2]))
        lines[where[0]:where[0] + len(old)] = new
    return "\n".join(lines)


def md5_text(text):
    return hashlib.md5(text.encode("utf-8")).hexdigest()


def read(path):
    return io.open(path, encoding="utf-8", newline="").read()


def write(real, text):
    """Write `text` at `real` in one step, after keeping the FIRST backup of what was there."""
    tmp = real + ".tmp-" + SLUG
    io.open(tmp, "w", encoding="utf-8", newline="").write(text)
    backup = real + ".bak-" + SLUG
    if not os.path.exists(backup):
        shutil.copy2(real, backup)
    shutil.copymode(real, tmp)
    os.replace(tmp, real)


def hold_the_plan_lock(root):
    """The planner's own lock, held until this process ends: strip_thinking is loaded by the proxy and a model-plan run ends with a gateway
    reload, so a reload between two writes of this script would start a half-installed gateway. Exits with nothing written after LOCK_WAIT."""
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


# ---- the evidence store, seeded once -----------------------------------------------------------------------------------------------

def seed_text():
    at = 1791100800.0                                                   # 2026-10-04 08:00 UTC: when the spend log was read
    models = {name: {"first_seen": at, "last_seen": at, "count": count, "error": "missing a thought_signature", "seed": SEED_NOTE}
              for name, count in sorted(SEED.items())}
    return json.dumps({"version": 1, "models": models}, indent=1, sort_keys=True)


def rollback(root, apply):
    for _repo, (live, before, after, _py) in sorted(FILES.items()):
        real = root + live
        backup = real + ".bak-" + SLUG
        what = "restore the backup" if os.path.exists(backup) else "no backup: nothing to undo"
        print("%s: %s" % (real, what if apply else "would " + what))
        if apply and os.path.exists(backup):
            shutil.copy2(backup, real)
    store = root + STORE
    ours = os.path.exists(store) and read(store) == seed_text()
    what = ("remove the seed file (the proxy has not changed it)" if ours else
            "keep the evidence file (the proxy has learned since)" if os.path.exists(store) else "no evidence file")
    print("%s: %s" % (store, what if apply else "would " + what))
    if apply and ours:
        os.remove(store)
    print(ROLLBACK_STEPS if apply else "\n(nothing was changed: add --apply)")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default="")
    ap.add_argument("--apply", action="store_true", help="write (without it: only say what would happen)")
    ap.add_argument("--rollback", action="store_true", help="undo this install (with --apply)")
    args = ap.parse_args()
    root = args.root
    lock = hold_the_plan_lock(root) if (USE_LOCK and args.apply) else None       # noqa: F841 - held until this process ends
    if args.rollback:
        return rollback(root, args.apply)
    hunks = split_diff(DIFF)
    plan, drift = [], []
    for repo, (live, before, after, is_python) in sorted(FILES.items()):
        real = root + live
        if not os.path.exists(real):
            drift.append("%s does not exist - this is not the host this change was written for" % real)
            continue
        text = read(real)
        have = md5_text(text)
        if have == after:
            print("%s: already installed (md5 %s)" % (real, have))
        elif have in PREREQ.get(live, {}):
            drift.append("%s: %s" % (real, PREREQ[live][have]))
        elif have != before:
            drift.append("%s: md5 %s is neither origin/main at %s (%s) nor the installed file (%s)" % (real, have, BASE, before, after))
        else:
            new = patch_text(text, hunks[repo], real)
            if md5_text(new) != after:
                drift.append("%s: the patch gives md5 %s, not the repo's %s" % (real, md5_text(new), after))
            else:
                if is_python:
                    ast.parse(new)
                plan.append((real, new))
                print("%s: md5 %s = origin/main at %s" % (real, have, BASE))
    if drift:
        for line in drift:
            print("DRIFT " + line)
        print("nothing written: a drifted file belongs to someone else's unfinished change")
        return 1
    seed = not os.path.exists(root + STORE)
    if not plan and not seed:
        print("already installed: every file has the repo's md5 and the evidence file exists, nothing to do")
        return 0
    for real, new in plan:
        if not args.apply:
            print("%s: would be patched" % real)
        else:
            write(real, new)
            print("%s: patched (first backup %s.bak-%s)" % (real, real, SLUG))
    if seed:
        if not args.apply:
            print("%s: would be seeded with %s" % (root + STORE, ", ".join(sorted(SEED))))
        else:
            os.makedirs(os.path.dirname(root + STORE), exist_ok=True)
            io.open(root + STORE, "w", encoding="utf-8").write(seed_text())
            print("%s: seeded with %s" % (root + STORE, ", ".join(sorted(SEED))))
    print(STEPS if args.apply else "\n(nothing was written: add --apply)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
