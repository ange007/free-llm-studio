#!/usr/bin/env python3
"""The last-chance queue, the gate and the timer on the gateway (LXC 104).

rig-model-2026-09-30-paid-money-is-spent-only-by-an-explicit-last-rung. Pay-as-you-go money is spent by one
explicit last rung: providers the owner marks `last chance` on the panel form the lane `last-chance`, appear
in no other lane, and only the worker ladder's key may call it. The incident this prevents from recurring:
the weekly replan ran on a post-reboot view and pinned two lanes to a paid provider
(overseer-opus-2026-09-13-the-weekly-replan-ran-on-a-post-reboot-view-and-pinned-two-lanes-to-a-paid-provider).

  gateway (104)   /usr/local/bin/model-plan       + the lane `last-chance` (queue order, 70000-token requests,
                                                   the provider's request caps, never probed), the marked
                                                   providers kept out of every other lane, the write refused on
                                                   a violation, "no free model for lane X: check the
                                                   catalogue/probe" for a lane with nothing free to lead it,
                                                   `last_chance_gate.handler` first in the callbacks
                  /usr/local/bin/provider-apply  + `last_chance` / `last_chance_order` in a panel request
                                                   (writes the policy's `last_chance:` block, answers with the
                                                   sentence the card shows)
                  /usr/local/bin/model-usage-json + usage.json `last_chance`: the queue and its spend per room
                                                   and provider, with the rung (additive, no version bump)
                  /etc/litellm/last_chance.py    new: the rules model-plan, the timer and the gate share
                  /etc/litellm/last_chance_gate.py  new: only the ladder's key (alias rung-last-chance) may
                                                   call the lane; every other caller is refused with a sentence
                                                   and a line in the journal and the refusal log
                  /usr/local/bin/last-chance-scrub + .service + .timer (every 10 min): removes a marked
                                                   provider from any lane but `last-chance` and raises ONE warn
                                                   notice (rig-notify)

/etc/litellm/providers.yaml is NOT touched: the panel writes its `last_chance:` block, and the live file has
drifted from the repo's, so it is left to the code that owns it.

The change is carried as unified diffs against the repo files at the commit before it (`BASE`), applied by
exact context: a hunk whose context is not in the live file exits non-zero and writes nothing (the live file
has drifted - look before going on). Files that do not exist yet are created and never overwritten. Nothing
is restarted or enabled here: the operator's commands are printed at the end, in order.

Usage:  python3 this.py [--root DIR] [--check]      (--root prefixes every path, for a rehearsal;
                                                     --check only says what would happen)
Idempotent; every touched file gets a .bak-<slug> copy beside it; Python is `ast`-checked before writing.
"""
import argparse
import ast
import io
import os
import shutil
import sys

SLUG = "paid-money-is-spent-only-by-an-explicit-last-rung-gateway"
BASE = "b63af30"
# repo path -> (live path, mode for a NEW file or None to keep the existing file's)
TARGETS = {
    "devtools-stacks/litellm/model-plan": ("/usr/local/bin/model-plan", None),
    "devtools-stacks/litellm/provider-apply": ("/usr/local/bin/provider-apply", None),
    "devtools-stacks/litellm/model-usage-json": ("/usr/local/bin/model-usage-json", None),
    "devtools-stacks/litellm/last_chance.py": ("/etc/litellm/last_chance.py", 0o644),
    "devtools-stacks/litellm/last_chance_gate.py": ("/etc/litellm/last_chance_gate.py", 0o644),
    "devtools-stacks/litellm/last-chance-scrub": ("/usr/local/bin/last-chance-scrub", 0o755),
    "devtools-stacks/litellm/last-chance-scrub.service": ("/etc/systemd/system/last-chance-scrub.service", 0o644),
    "devtools-stacks/litellm/last-chance-scrub.timer": ("/etc/systemd/system/last-chance-scrub.timer", 0o644),
}
STEPS = """
Installed on the gateway. Next, as root on the gateway, in this order:

  1. install -d /var/lib/litellm                   # the gate's refusal log lives here
  2. systemctl daemon-reload && systemctl enable --now last-chance-scrub.timer
  3. model-plan --verify                          # every free lane, probed live, as before
  4. model-plan --apply                           # preview only: prints the diff, writes nothing
  5. model-plan --apply --write                   # installs; adds last_chance_gate.handler FIRST in the
                                                  # callbacks and reloads litellm
  6. journalctl -u litellm --since -2min | grep last_chance_gate   # the gate loaded, no traceback
  7. last-chance-scrub --check                    # exit 0 and no output: no marked provider outside the queue

Nothing is marked yet, so steps 3-5 change nothing but the callback list until the owner ticks a provider
on the panel card. The rung key is made on the devtools host (last-chance-key), not here.
"""

DIFF = r'''
diff --git a/devtools-stacks/litellm/last-chance-scrub b/devtools-stacks/litellm/last-chance-scrub
new file mode 100755
index 0000000..6beebc0
--- /dev/null
+++ b/devtools-stacks/litellm/last-chance-scrub
@@ -0,0 +1,159 @@
+#!/usr/bin/env python3
+# -*- coding: utf-8 -*-
+"""Take any last-chance provider out of the lanes it must not be in, and say so once.
+
+rig-model-2026-09-30-paid-money-is-spent-only-by-an-explicit-last-rung, item 2. `model-plan --apply --write`
+refuses to write a config in which a provider marked last chance (`last_chance:` in providers.yaml) serves
+a lane other than `last-chance`. This is the second line, for whatever writes the config without going
+through it: a hand edit, an older model-plan, `provider-apply` registering a provider, a restore from a
+backup. A timer on the gateway (last-chance-scrub.timer, every 10 minutes) runs it.
+
+What it does, when - and only when - the live config has such a deployment:
+
+  1. removes each one from `model_list`, renumbers the surviving links of the lanes it touched
+     (`-fbN`), rewrites their chain rows and the fallback rows that named them;
+  2. writes the config in one step (a temporary file in the same directory, then a rename) after copying
+     the previous one to config.yaml.bak-last-chance, and asks `litellm-reload` to apply it;
+  3. raises ONE warn notice through the rig's notice path (`rig-notify`), naming the lanes and models. The
+     notice text is stable for a given set, so the notifier's own duplicate hold keeps a timer from
+     repeating itself.
+
+With nothing to remove it prints nothing and exits 0, so the timer's journal stays empty on a healthy rig.
+It never adds anything and never touches a lane's order: it is the smallest edit that restores the rule.
+
+    last-chance-scrub             fix the live config (the timer's call)
+    last-chance-scrub --check     print what would be removed, change nothing, exit 1 when there is something
+"""
+import argparse
+import copy
+import io
+import json
+import os
+import subprocess
+import sys
+
+import yaml
+
+HERE = os.path.dirname(os.path.abspath(__file__))
+for _base in (HERE, "/etc/litellm"):
+    if os.path.isfile(os.path.join(_base, "last_chance.py")) and _base not in sys.path:
+        sys.path.insert(0, _base)
+import last_chance                                          # noqa: E402
+
+POLICY = os.environ.get("LITELLM_POLICY", "/etc/litellm/providers.yaml")
+CONFIG = os.environ.get("LITELLM_CONFIG", "/etc/litellm/config.yaml")
+REGISTRY = os.environ.get("LITELLM_REGISTRY", "/etc/litellm/providers-registry.json")
+PLAN_LOCK = os.environ.get("LITELLM_PLAN_LOCK", "/run/model-plan.lock")
+NOTIFY = "/usr/local/bin/rig-notify"
+RELOAD = "/usr/local/bin/litellm-reload"
+PROVIDER_ALIAS = {"nim": "nvidia_nim", "google": "gemini", "ollama": "ollama_chat",
+                  "openrouter-free": "openrouter", "openrouter": "openrouter", "mistral": "mistral",
+                  "groq": "groq"}
+
+
+def entry_names_for(registry):
+    """`params -> {every name the deployment can be filed under}`: the same reading as model-plan's
+    `baskets_of_entry` (api_base against the registry, then the model prefix), without importing it."""
+    providers = (registry or {}).get("providers") or []
+
+    def names(params):
+        found = set()
+        base = str(params.get("api_base") or "").rstrip("/")
+        if base:
+            for item in providers:
+                if str(item.get("api_base") or "").rstrip("/") == base:
+                    found |= {str(item.get("allowance") or ""), str(item.get("id") or "")}
+        head = str(params.get("model") or "").split("/", 1)[0]
+        if head and head != "openai":
+            found.add(head)
+            found |= {basket for basket, prefix in PROVIDER_ALIAS.items() if prefix == head}
+        return {name for name in found if name}
+    return names
+
+
+def scrub_file(cfg, pol, registry, write, notify):
+    """Scrub `cfg` (a loaded config). Returns the removed `(model_name, model)` pairs.
+
+    `write(cfg)` persists and reloads; `notify(text)` raises the notice. Both are only called when
+    something was removed.
+    """
+    removed = last_chance.scrub(cfg, pol, entry_names_for(registry), registry)
+    if not removed:
+        return []
+    write(cfg)
+    lanes = sorted({last_chance.base_lane(name) for name, _model in removed})
+    notify("last-chance-scrub took %d deployment(s) of a last-chance provider out of the live config: %s "
+           "(lane(s) %s). Only the `last-chance` lane may serve that provider; run `model-plan --apply "
+           "--write` to rebuild the lanes."
+           % (len(removed), ", ".join(sorted({model for _n, model in removed})[:6]), ", ".join(lanes)))
+    return removed
+
+
+def _load_registry():
+    try:
+        return json.load(io.open(REGISTRY, encoding="utf-8")) or {"providers": []}
+    except Exception:                                         # noqa: BLE001
+        return {"providers": []}
+
+
+def _write(cfg):
+    import tempfile
+    backup = CONFIG + ".bak-last-chance"
+    with io.open(CONFIG, encoding="utf-8") as src, io.open(backup, "w", encoding="utf-8") as dst:
+        dst.write(src.read())
+    text = yaml.safe_dump(cfg, allow_unicode=True, sort_keys=False)
+    yaml.safe_load(text)
+    mode = os.stat(CONFIG).st_mode & 0o7777
+    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(CONFIG), prefix=".config.yaml.")
+    try:
+        with os.fdopen(fd, "w", encoding="utf-8") as handle:
+            handle.write(text)
+            handle.flush()
+            os.fsync(handle.fileno())
+        os.chmod(tmp, mode)
+        os.replace(tmp, CONFIG)
+    except BaseException:
+        try:
+            os.unlink(tmp)
+        except OSError:
+            pass
+        raise
+    done = subprocess.run([RELOAD, "--why", "last-chance-scrub"], capture_output=True, text=True, timeout=900)
+    print("proxy reload:", "ok" if done.returncode == 0 else (done.stderr or "")[:200])
+
+
+def _notify(text):
+    subprocess.run([NOTIFY, "--quiet", "--severity", "warning", "--kind", "last-chance-scrub",
+                    "--source", "last-chance-scrub", "--category", "models", text], check=False, timeout=30)
+
+
+def main(argv=None):
+    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
+    ap.add_argument("--check", action="store_true", help="print what would be removed; change nothing")
+    args = ap.parse_args(argv)
+    pol = yaml.safe_load(io.open(POLICY, encoding="utf-8")) or {}
+    if not last_chance.baskets(pol):
+        return 0
+    cfg = yaml.safe_load(io.open(CONFIG, encoding="utf-8")) or {}
+    if args.check:
+        stray = last_chance.violations(cfg, pol, entry_names_for(_load_registry()), _load_registry())
+        for lane, model in stray:
+            print("%s serves %s" % (lane, model))
+        return 1 if stray else 0
+    # The same lock model-plan takes to write the config: if it is writing right now it enforces the rule
+    # itself (it refuses a write that breaks it), and this run has nothing to add.
+    import fcntl
+    try:
+        lock = io.open(PLAN_LOCK, "w")
+        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
+    except OSError:
+        print("model-plan is writing the config right now - not touching it")
+        return 0
+    removed = scrub_file(copy.deepcopy(cfg), pol, _load_registry(), _write, _notify)
+    for lane, model in removed:
+        print("removed %s: %s" % (lane, model))
+    return 0
+
+
+if __name__ == "__main__":
+    sys.exit(main())
diff --git a/devtools-stacks/litellm/last-chance-scrub.service b/devtools-stacks/litellm/last-chance-scrub.service
new file mode 100644
index 0000000..25d3071
--- /dev/null
+++ b/devtools-stacks/litellm/last-chance-scrub.service
@@ -0,0 +1,12 @@
+[Unit]
+Description=Take any last-chance provider out of the lanes it must not be in
+# rig-model-2026-09-30-paid-money-is-spent-only-by-an-explicit-last-rung item 2. Silent when the live
+# config is clean; one warn notice (rig-notify) and one litellm reload when it removes something.
+After=litellm.service
+OnFailure=rig-notify@%n.service
+
+[Service]
+Type=oneshot
+ExecStart=/usr/local/bin/last-chance-scrub
+Nice=10
+TimeoutStartSec=1000
diff --git a/devtools-stacks/litellm/last-chance-scrub.timer b/devtools-stacks/litellm/last-chance-scrub.timer
new file mode 100644
index 0000000..23d6466
--- /dev/null
+++ b/devtools-stacks/litellm/last-chance-scrub.timer
@@ -0,0 +1,10 @@
+[Unit]
+Description=Every 10 minutes: keep last-chance providers out of every lane but last-chance
+
+[Timer]
+OnBootSec=3min
+OnUnitActiveSec=10min
+AccuracySec=30s
+
+[Install]
+WantedBy=timers.target
diff --git a/devtools-stacks/litellm/last_chance.py b/devtools-stacks/litellm/last_chance.py
new file mode 100644
index 0000000..80a643f
--- /dev/null
+++ b/devtools-stacks/litellm/last_chance.py
@@ -0,0 +1,234 @@
+# -*- coding: utf-8 -*-
+"""The `last-chance` lane: pay-as-you-go money is spent by one explicit last rung and by nothing else.
+
+rig-model-2026-09-30-paid-money-is-spent-only-by-an-explicit-last-rung. Two kinds of paid provider exist
+on this rig. A subscription such as OpenCode is a normal lane member (opencode-usage and its purse rule
+it). A pay-as-you-go account the owner marks *last chance* (OpenRouter credit, for instance) is different:
+it forms ONE ordered queue, the lane `last-chance`, and appears in no other lane. The only way onto that
+lane is the worker ladder's last rung (`rigcore.common.ladder`), for a room whose free rungs have failed.
+
+This module is the pure half, shared by the three programs that must agree on the words:
+
+  * `model-plan` (builds the lane, refuses a write that breaks the invariant),
+  * `last-chance-scrub` (the timer: removes any entry that breaks it from the live config),
+  * `last_chance_gate` (the gateway callback: refuses every caller but the ladder's key).
+
+No I/O, no litellm import: everything takes plain dicts, so a test needs nothing installed.
+
+Policy shape (`providers.yaml`), written by the panel through `provider-apply`:
+
+    last_chance:
+      openrouter-free: 1     # the allowance basket -> the place in the queue (1 is tried first)
+      some-other: false      # switched off again; the entry stays so the file remembers it was there
+
+The enforcement key. The ladder does not use the room's own key for this rung: `dispatch.switch_profile`
+puts the key kept in the canvas profile `rung-last-chance` on the room, and the gateway callback lets
+`last-chance` be called by that key alone (`RUNG_ALIAS`). A room key, the shared bridge key and the master
+key are refused with `REFUSAL` and the refusal is logged.
+"""
+import re
+
+LANE = "last-chance"
+# The virtual key's alias on the gateway, and the canvas profile that keeps its value for the ladder.
+RUNG_ALIAS = "rung-last-chance"
+RUNG_PROFILE = "rung-last-chance"
+_LINK = re.compile(r"-fb\d+$")
+NO_ORDER = 10 ** 6
+# Two names for one account (allowance basket, registry id): marking either marks both.
+SAME_ACCOUNT = (("openrouter", "openrouter-free"), ("opencode", "opencode-go"), ("nvidia_nim", "nim"))
+
+REFUSAL = ("the lane `last-chance` spends pay-as-you-go money and is reachable only by the worker ladder's "
+           "last rung, for a room whose free rungs have failed. This caller ('%s') is not that key, so "
+           "the request was refused and logged. Free lanes: code, plan, review, reasoning, strong.")
+RUNG_KEY_ELSEWHERE = ("the last-chance key may call only the lane `last-chance` (asked for '%s'). "
+                      "Refused and logged.")
+
+
+def base_lane(name):
+    """`code-fb2` -> `code`; `litellm_proxy/last-chance` -> `last-chance`."""
+    return _LINK.sub("", str(name or "").split("/")[-1])
+
+
+def queue(pol):
+    """`[(order, basket)]` for the providers marked last chance, in the order they are tried.
+
+    A value of `false`/`null`/`0` is off. `true` (a flag with no number) sorts after every numbered entry,
+    and ties are broken by name, so the queue never depends on the order the file lists things in.
+    """
+    raw = (pol or {}).get("last_chance") or {}
+    rows = []
+    if not isinstance(raw, dict):
+        return rows
+    for basket, value in raw.items():
+        if isinstance(value, dict):
+            if value.get("on") is False:
+                continue
+            value = value.get("order", True)
+        if value is False or value is None or value == 0:
+            continue
+        if value is True:
+            order = NO_ORDER
+        else:
+            try:
+                order = int(value)
+            except (TypeError, ValueError):
+                continue
+        rows.append((order, str(basket)))
+    rows.sort(key=lambda row: (row[0], row[1]))
+    return rows
+
+
+def baskets(pol):
+    """The marked baskets, in queue order."""
+    return [basket for _order, basket in queue(pol)]
+
+
+def names_of(pol, registry=None):
+    """Every name a marked provider goes by: its basket, and the registry id / allowance it is filed under.
+
+    A provider has more than one name in our files (`openrouter-free` the basket, `openrouter` the registry
+    id and the LiteLLM prefix). A check that knew only one would let the other through.
+    """
+    names = set(baskets(pol))
+    # The pairs the registry would give, for a host whose registry cannot be read: same account, two names.
+    for pair in SAME_ACCOUNT:
+        if set(pair) & names:
+            names |= set(pair)
+    for item in ((registry or {}).get("providers") or []):
+        if not isinstance(item, dict):
+            continue
+        pair = {str(item.get("allowance") or ""), str(item.get("id") or "")} - {""}
+        if pair & names:
+            names |= pair
+    return names
+
+
+def rank_of(provider, pol, registry=None):
+    """The place of `provider` in the queue (0 first), or None when it is not marked last chance."""
+    order = baskets(pol)
+    for place, basket in enumerate(order):
+        if provider in names_of({"last_chance": {basket: 1}}, registry):
+            return place
+    return None
+
+
+def split_pool(models, pol, registry=None):
+    """`(free_of_it, marked)`: the catalogue rows a normal lane may plan from, and the queue's own.
+
+    The marked rows are ordered by the queue place of their provider first (stable inside it), so the
+    caller's own scoring only decides the order WITHIN one provider.
+    """
+    marked_names = names_of(pol, registry)
+    rest, marked = [], []
+    for row in models:
+        (marked if str(row.get("provider") or "") in marked_names else rest).append(row)
+    marked.sort(key=lambda row: rank_of(str(row.get("provider") or ""), pol, registry) or 0)
+    return rest, marked
+
+
+def _offenders(cfg, pol, entry_names, registry=None):
+    """The `model_list` entries of a marked provider that sit in a lane other than `last-chance`."""
+    marked = names_of(pol, registry)
+    if not marked:
+        return []
+    out = []
+    for entry in (cfg or {}).get("model_list") or []:
+        if not isinstance(entry, dict) or base_lane(entry.get("model_name")) == LANE:
+            continue
+        if set(entry_names(entry.get("litellm_params") or {}) or ()) & marked:
+            out.append(entry)
+    return out
+
+
+def _pair(entry):
+    return (str(entry.get("model_name") or ""), str((entry.get("litellm_params") or {}).get("model") or "?"))
+
+
+def violations(cfg, pol, entry_names, registry=None):
+    """`[(model_name, model)]` for every deployment of a marked provider that sits in a lane other than
+    `last-chance`. `entry_names(params)` maps a deployment's `litellm_params` to the names it can be filed
+    under (model-plan's `baskets_of_entry`)."""
+    return [_pair(e) for e in _offenders(cfg, pol, entry_names, registry)]
+
+
+def _rechain(cfg, lane):
+    """Renumber `lane`'s surviving links 1..k, promote the first link when the head went, and rewrite the
+    chain rows for it. Leaves a lane with no deployment left alone (nothing to route to is the caller's
+    report, not something this can repair)."""
+    entries = cfg.get("model_list") or []
+    rows = [e for e in entries if base_lane(e.get("model_name")) == lane]
+    if not rows:
+        return
+    heads = [e for e in rows if str(e.get("model_name")) == lane]
+    links = sorted((e for e in rows if str(e.get("model_name")) != lane),
+                   key=lambda e: int(re.search(r"(\d+)$", str(e["model_name"])).group(1)))
+    if not heads and links:
+        first = links.pop(0)
+        first["model_name"] = lane
+        heads = [first]
+    for number, entry in enumerate(links, 1):
+        entry["model_name"] = "%s-fb%d" % (lane, number)
+    chain = ["%s-fb%d" % (lane, n) for n in range(1, len(links) + 1)]
+    settings = cfg.setdefault("router_settings", {})
+    kept = [row for row in (settings.get("fallbacks") or [])
+            if not (isinstance(row, dict) and any(base_lane(head) == lane for head in row))]
+    if chain:
+        kept.append({lane: chain})
+        for position, link in enumerate(chain):
+            if chain[position + 1:]:
+                kept.append({link: chain[position + 1:]})
+    settings["fallbacks"] = kept
+
+
+def scrub(cfg, pol, entry_names, registry=None):
+    """Remove every violating deployment from `cfg` in place; returns the `violations()` list it removed.
+
+    The lanes it touched are renumbered so that no chain row names a deployment that is gone, and a lane
+    whose head was removed is headed by its first surviving link.
+    """
+    bad = _offenders(cfg, pol, entry_names, registry)
+    if not bad:
+        return []
+    found = [_pair(e) for e in bad]
+    ids = {id(e) for e in bad}
+    lanes = {base_lane(e.get("model_name")) for e in bad}
+    cfg["model_list"] = [e for e in cfg["model_list"] if id(e) not in ids]
+    for lane in sorted(lanes):
+        _rechain(cfg, lane)
+    return found
+
+
+def hooked(cfg, module_present, name="last_chance_gate.handler"):
+    """Put the gate FIRST in `litellm_settings.callbacks` when its module is installed; True when added.
+
+    First, not last: a request the gate refuses must never reach `rpm_gate`, which would hold it in a
+    queue for up to 30 s before anybody said no.
+    """
+    if not module_present:
+        return False
+    settings = cfg.setdefault("litellm_settings", {}) or {}
+    cfg["litellm_settings"] = settings
+    callbacks = settings.get("callbacks") or []
+    if isinstance(callbacks, str):
+        callbacks = [callbacks]
+    if name in callbacks:
+        return False
+    settings["callbacks"] = [name] + list(callbacks)
+    return True
+
+
+def decide(model, key_alias):
+    """`(allowed, why)` for one request: the gate's whole rule.
+
+    `last-chance` (or a link of it) is allowed for the ladder's key only; that key is allowed nothing else.
+    Everything else is not this gate's business.
+    """
+    lane = base_lane(model)
+    alias = str(key_alias or "")
+    if lane == LANE:
+        if alias == RUNG_ALIAS:
+            return True, ""
+        return False, REFUSAL % (alias or "no key alias")
+    if alias == RUNG_ALIAS and lane:
+        return False, RUNG_KEY_ELSEWHERE % lane
+    return True, ""
diff --git a/devtools-stacks/litellm/last_chance_gate.py b/devtools-stacks/litellm/last_chance_gate.py
new file mode 100644
index 0000000..f87deff
--- /dev/null
+++ b/devtools-stacks/litellm/last_chance_gate.py
@@ -0,0 +1,97 @@
+# -*- coding: utf-8 -*-
+"""Only the worker ladder's key may call the `last-chance` lane (rig-model-2026-09-30-paid-money-is-
+spent-only-by-an-explicit-last-rung, item 3).
+
+`last-chance` is the queue of pay-as-you-go providers the owner marked on the panel. It is spent by one
+caller: a room the ladder has moved to its last rung after the free rungs failed. The ladder does that with
+`dispatch.switch_profile`, which puts the key kept in the canvas profile `rung-last-chance` on the room.
+This callback is the gateway's half of that contract:
+
+  * a request for `last-chance` (or `last-chance-fbN`) is admitted when the caller's key alias is
+    `rung-last-chance` and refused with a 403 and a sentence otherwise - a room key, the bridge's shared
+    key, the master key and a key with no alias are all "otherwise";
+  * that key may call nothing but `last-chance`.
+
+Why a key and not a header or a flag in the request: the ladder runs in the bridge container, which holds
+no management token and cannot edit a room's key (`rigcore.handover` says so at length), and the clean
+round that follows a lane switch runs on the shared key. A key kept in the canvas profile store is the one
+thing both processes can already hand to a room, and it carries a money cap of its own
+(`max_budget`/`budget_duration`, set by `last-chance-key`).
+
+Fail-closed. Unlike `rpm_gate`, whose failures return the payload untouched, an error inside this hook
+REFUSES a `last-chance` request: the lane spends money, and "could not decide" is not a yes. Requests for
+any other lane are passed through whatever happens here.
+
+Every refusal is one line in the journal and one JSON line in `LAST_CHANCE_LOG`
+(default /var/lib/litellm/last-chance-refusals.jsonl) with the alias, the model and the room the caller
+named in `x-litellm-spend-logs-metadata` (a claim, not an identity). Every admitted call is one journal
+line as well: this is the only place that sees each spend of the queue.
+"""
+import json
+import os
+import sys
+import time
+
+sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
+import last_chance                                          # noqa: E402
+
+try:
+    from litellm.integrations.custom_logger import CustomLogger
+except Exception:                                           # noqa: BLE001 - tests import this without litellm
+    class CustomLogger(object):                             # type: ignore[no-redef]
+        pass
+
+try:
+    from fastapi import HTTPException
+except Exception:                                           # noqa: BLE001
+    class HTTPException(Exception):                         # type: ignore[no-redef]
+        def __init__(self, status_code=500, detail=None):
+            super().__init__(str(detail))
+            self.status_code = status_code
+            self.detail = detail
+
+LOG = os.environ.get("LAST_CHANCE_LOG", "/var/lib/litellm/last-chance-refusals.jsonl")
+
+
+def _room_claimed(data):
+    """The room a caller says it is, from the spend-log metadata the proxy already parsed. Best effort."""
+    meta = (data or {}).get("metadata") or {}
+    said = meta.get("spend_logs_metadata") if isinstance(meta, dict) else None
+    if isinstance(said, dict):
+        return str(said.get("room") or "")
+    return ""
+
+
+def _record(kind, alias, model, room, why=""):
+    line = {"at": int(time.time()), "kind": kind, "alias": alias, "model": model, "room": room[:36]}
+    if why:
+        line["why"] = why[:240]
+    print("last_chance_gate: %s %s" % (kind, json.dumps(line, sort_keys=True)))
+    try:
+        with open(LOG, "a", encoding="utf-8") as handle:
+            handle.write(json.dumps(line, sort_keys=True) + "\n")
+    except OSError:
+        pass                                                 # the journal line above is the record
+
+
+class LastChanceGate(CustomLogger):
+    """Admit or refuse a request before anything else in the callback list sees it."""
+
+    async def async_pre_call_hook(self, user_api_key_dict, cache, data, call_type):
+        model = str((data or {}).get("model") or "")
+        try:
+            alias = str(getattr(user_api_key_dict, "key_alias", None) or "")
+            allowed, why = last_chance.decide(model, alias)
+        except Exception as error:                           # noqa: BLE001
+            if last_chance.base_lane(model) != last_chance.LANE:
+                return data
+            allowed, why, alias = False, "the gate could not decide (%s), so it refused" % str(error)[:80], ""
+        if allowed:
+            if last_chance.base_lane(model) == last_chance.LANE:
+                _record("admitted", alias, model, _room_claimed(data))
+            return data
+        _record("refused", alias, model, _room_claimed(data), why)
+        raise HTTPException(status_code=403, detail={"error": why})
+
+
+handler = LastChanceGate()
diff --git a/devtools-stacks/litellm/model-plan b/devtools-stacks/litellm/model-plan
index 327c5f0..b91df68 100644
--- a/devtools-stacks/litellm/model-plan
+++ b/devtools-stacks/litellm/model-plan
@@ -1075,7 +1075,7 @@ def score(item, want):
     return (-(quality + measured), item.get("latency") or 10_000, item.get("price_in") or 0)
 
 
-AGENT_TIERS = ("code", "review", "reasoning", "plan", "plan-paid", "strong")
+AGENT_TIERS = ("code", "review", "reasoning", "plan", "plan-paid", "strong", "last-chance")
 # rig-bridge-2026-09-28-review-that-converges >>
 # Two chat lanes with no tool-calling requirement (the static reviewer and the arbiter, design item 2):
 # still text-only completions, so the same modality guard as AGENT_TIERS applies, just not the
@@ -1429,6 +1429,161 @@ def chain_deadline_hooked(cfg):
 # << a-chain-has-no-wall-clock
 
 
+# rig-model-2026-09-30-paid-money-is-spent-only-by-an-explicit-last-rung >>
+# Pay-as-you-go money is spent by one explicit last rung. The pure rules (the queue, the invariant, the
+# gate's decision) live in `last_chance.py` beside this file (installed to /etc/litellm): this section is
+# the planner's half - which catalogue rows belong to the queue, what the queue looks like, and the two
+# refusals (a lane with no free model; a write that would put a marked provider in another lane).
+def _load_last_chance():
+    import importlib.util
+    here = os.path.dirname(os.path.abspath(__file__))
+    for base in (here, "/etc/litellm"):
+        path = os.path.join(base, "last_chance.py")
+        if not os.path.isfile(path):
+            continue
+        spec = importlib.util.spec_from_file_location("last_chance", path)
+        module = importlib.util.module_from_spec(spec)
+        try:
+            spec.loader.exec_module(module)
+        except Exception as error:                                # noqa: BLE001
+            print("  [!!] %s: %s" % (path, str(error)[:90]))
+            continue
+        return module
+    return None
+
+
+LAST_CHANCE = _load_last_chance()
+LAST_CHANCE_LANE = "last-chance"
+LAST_CHANCE_GATE_MODULE = "/etc/litellm/last_chance_gate.py"
+# The queue's own request size is a room lane's: 70000 tokens (the agent profile's condenser ceiling).
+# `providers.yaml` may override any key under `last_chance_tier:`.
+LAST_CHANCE_TIER = {"want": "quality", "rating_category": "agentic", "request_tokens": 70000,
+                    "min_quality": 50, "max_step_seconds": 90}
+LAST_CHANCE_PER_PROVIDER = 3          # models taken from one provider before the next provider's turn
+# Lanes that are paid on purpose: no free model is expected there, so item 5's alert does not apply.
+PAID_BY_DESIGN_LANES = ("plan-paid",)
+NO_FREE_LANES = {}                    # lane -> the sentence, for the lanes left as they were this run
+
+
+def last_chance_registry():
+    try:
+        return json.load(io.open(OLLAMA_REGISTRY, encoding="utf-8")) or {"providers": []}
+    except Exception:                                             # noqa: BLE001
+        return {"providers": []}
+
+
+def last_chance_baskets(pol):
+    return LAST_CHANCE.baskets(pol) if LAST_CHANCE is not None else []
+
+
+def last_chance_broken(pol):
+    """A sentence when the policy marks providers but `last_chance.py` cannot be loaded, else ''.
+    Writing in that state would silently drop the invariant, so the writer refuses."""
+    if LAST_CHANCE is None and (pol.get("last_chance") or {}):
+        return ("providers.yaml marks last-chance providers but last_chance.py is not installed next to "
+                "model-plan or in /etc/litellm - refusing to plan without the rule that keeps their money "
+                "out of the other lanes")
+    return ""
+
+
+def last_chance_hooked(cfg):
+    """List `last_chance_gate.handler` FIRST in litellm_settings.callbacks when its module is installed.
+    True when it had to be added."""
+    if LAST_CHANCE is None:
+        return False
+    return LAST_CHANCE.hooked(cfg, os.path.exists(LAST_CHANCE_GATE_MODULE))
+
+
+def last_chance_tier(pol):
+    tier = dict(LAST_CHANCE_TIER)
+    tier.update(pol.get("last_chance_tier") or {})
+    return tier
+
+
+def split_by_last_chance(models, pol):
+    """`(rest, marked)`: the rows every ordinary lane plans from, and the queue's own rows."""
+    if LAST_CHANCE is None or not last_chance_baskets(pol):
+        return list(models), []
+    return LAST_CHANCE.split_pool(models, pol, last_chance_registry())
+
+
+def plan_last_chance(marked, pol):
+    """The `last-chance` lane: the marked providers' tool-capable models, provider by provider in the
+    configured order (the panel's number), best first within one provider.
+
+    The order is the owner's, so none of the reorder passes an ordinary lane goes through (adjacency, one
+    head per provider, ...) is applied: a queue that a scoring pass could shuffle is not a queue. Each
+    candidate still passes `eligible()` - deny list, key, the 70000-token request size and the provider's
+    request cap - and must be measured or declared tool-capable.
+    """
+    if LAST_CHANCE is None or not marked:
+        return []
+    tier = last_chance_tier(pol)
+    registry = last_chance_registry()
+    # A priced model is bought only while the provider's `paid:` switch is on: `openrouter-watch` turns that
+    # switch off when the day's money cap is reached, and the queue must stop offering the priced band with
+    # it (the provider's free band stays). Both names of an account count as one.
+    paid_on = LAST_CHANCE.names_of({"last_chance": {p: 1 for p, ok in (pol.get("paid") or {}).items() if ok}},
+                                   registry)
+    marked = [row for row in marked if row.get("free") or str(row.get("provider") or "") in paid_on]
+    for row in marked:
+        for flag in LANE_FLAGS:
+            row.pop(flag, None)
+    good = [row for row in marked if eligible(row, tier, pol, LAST_CHANCE_LANE) and row.get("tool_call")]
+    normalize_pool(good, LAST_CHANCE_LANE, tier)
+    for row in good:
+        weighted_score(row, tier.get("want") or "quality", tier, LAST_CHANCE_LANE)
+    ranked = sorted(good, key=lambda row: stable_key(row, LAST_CHANCE_LANE))
+    picked = []
+    for basket in last_chance_baskets(pol):
+        names = LAST_CHANCE.names_of({"last_chance": {basket: 1}}, registry)
+        picked.extend([row for row in ranked if str(row.get("provider") or "") in names]
+                      [:int(pol.get("last_chance_per_provider") or LAST_CHANCE_PER_PROVIDER)])
+    return picked
+
+
+def no_free_head(name, tier, pool, picked, pol):
+    """The sentence to raise when lane `name` has no free model to lead it, else ''.
+
+    A lane is headed by a paid deployment only when a free candidate existed and lost on merit (that is the
+    subscription's place on plan and review). When the lane's pool holds NO eligible free model - the
+    catalogue is empty, unread or not probed yet - a paid head is not a choice, it is what is left, and
+    that is how a post-reboot replan pinned two lanes to a paid provider (2026-09-13). The lane is then
+    left as it is.
+    """
+    if name in PAID_BY_DESIGN_LANES or name == LAST_CHANCE_LANE:
+        return ""
+    paid = {p for p, ok in (pol.get("paid") or {}).items() if ok}
+
+    def is_paid(row):
+        return row.get("provider") in paid and not row.get("free")
+
+    if picked and not is_paid(picked[0]):
+        return ""
+    if any(eligible(row, tier, pol, name) for row in pool if not is_paid(row)):
+        return ""
+    return "no free model for lane %s: check the catalogue/probe" % name
+
+
+def last_chance_violations(cfg, pol):
+    """`[(model_name, model)]` of marked-provider deployments outside the `last-chance` lane."""
+    if LAST_CHANCE is None:
+        return []
+    return LAST_CHANCE.violations(cfg, pol, lambda params: baskets_of_entry(params, pol),
+                                  last_chance_registry())
+
+
+def notify_warn(text, kind):
+    """One warn notice through the rig's own notice path (rig-notify writes the notices file first)."""
+    try:
+        subprocess.run(["/usr/local/bin/rig-notify", "--quiet", "--severity", "warning", "--kind", kind,
+                        "--source", "model-plan", "--category", "models", text],
+                       check=False, timeout=30)
+    except Exception:                                             # noqa: BLE001 - a refusal is never silent
+        pass
+# << rig-model-2026-09-30-paid-money-is-spent-only-by-an-explicit-last-rung
+
+
 def local_context_fallbacks(cfg):
     """Give each local model group that has ordinary fallbacks the same list under context_window_fallbacks.
 
@@ -2346,7 +2501,8 @@ def chain_for(name, tier, models, pol, depth=None, prober=None, store=None, time
     paid_providers = {p for p, ok in (pol.get("paid") or {}).items() if ok}
     paid_tiers = set(pol.get("paid_tiers") or ())
     fallback_only = set(pol.get("paid_fallback_only") or ())
-    if paid_providers and paid_tiers and name not in paid_tiers and name not in fallback_only:
+    if (paid_providers and paid_tiers and name not in paid_tiers and name not in fallback_only
+            and name != LAST_CHANCE_LANE):
         models = [m for m in models if m.get("provider") not in paid_providers]
     """Primary plus fallbacks, each from a different provider, with the local model as the floor.
 
@@ -3904,6 +4060,13 @@ def main():
                               e.get("litellm_params") or {}, pol))
                 for e in chain) or "(no deployment)"))
         offences = paid_fallback_violations(cfg, pol)
+        stray = last_chance_violations(cfg, pol)
+        if stray:
+            print("[!!] REFUSED: %d last-chance deployment(s) sit in a lane other than `last-chance`:"
+                  % len(stray))
+            for lane, model in stray[:10]:
+                print("     %s: %s" % (lane, model))
+            return 1
         if not offences:
             print("ok: every lane `paid_fallback_only` names keeps its paid deployments at the tail "
                   "of its chain. This config would not be refused.")
@@ -3954,6 +4117,21 @@ def main():
     enabled -= set(broken_providers)
     paid_providers = {name for name, allowed in (pol.get("paid") or {}).items() if allowed}
     enabled |= paid_providers
+    # rig-model-2026-09-30-paid-money-is-spent-only-by-an-explicit-last-rung >>
+    # A provider marked last-chance is planned for the `last-chance` lane whether or not `enabled` lists it:
+    # the mark is the owner's instruction. It is still out of the planning when it is paused or refusing.
+    lc_names = set()
+    lc_broken = last_chance_broken(pol)
+    if lc_broken:
+        print("  [!!] %s" % lc_broken)
+        return 1
+    if LAST_CHANCE is not None and last_chance_baskets(pol):
+        lc_names = LAST_CHANCE.names_of(pol, last_chance_registry())
+        enabled |= (lc_names - set(on_pause) - set(broken_providers))
+        print("Last chance (queue order): %s" % ", ".join(
+            "%d %s" % (n + 1, b) for n, b in enumerate(last_chance_baskets(pol))))
+    NO_FREE_LANES.clear()
+    # << rig-model-2026-09-30-paid-money-is-spent-only-by-an-explicit-last-rung
     # A spent purse is a consequence, not a footnote. Crossing the ceiling used to change nothing here:
     # the planner re-planned three lanes onto a subscription window at 100% of 85 within the same hour,
     # because the only reading of the purse was a per-model capacity that returns `None` for the free
@@ -3985,7 +4163,10 @@ def main():
         for m in items:
             if prov == "ollama" and allowed_local and m["id"] not in allowed_local:
                 continue
-            if prov in free_providers:
+            # rig-model-2026-09-30-paid-money-is-spent-only-by-an-explicit-last-rung: the queue's providers
+            # keep the catalogue's own verdict. "Free within the provider's credit" is exactly what they are
+            # not - a priced OpenRouter model is money, and the price ceiling in `eligible()` reads this flag.
+            if prov in free_providers and prov not in lc_names:
                 m["free"] = True          # free within the provider's credit or free tier
             # A provider that does not carry tool-call identifiers cannot be a link in a chain: a
             # conversation switched to it loses track of its own calls. The details are in the policy.
@@ -4011,6 +4192,12 @@ def main():
                 m["_purse_spent"] = purse_spent[prov]
             models.append(m)
     print("Catalogue: %d models from the enabled services (%s)" % (len(models), ", ".join(sorted(enabled))))
+    # rig-model-2026-09-30-paid-money-is-spent-only-by-an-explicit-last-rung: from here on `models` is what
+    # the ordinary lanes plan from; a marked provider's rows are in `lc_models` and nowhere else.
+    models, lc_models = split_by_last_chance(models, pol)
+    if lc_models:
+        print("  %d of them belong to the last-chance queue and are kept out of every other lane"
+              % len(lc_models))
     # rig-model-46: the `reliab` column below is a rate over a stated window, and says so here, because
     # the same figure without a window produced a wrong recommendation from a human reader in minutes.
     print("Reliability: %s" % reliability_legend())
@@ -4020,6 +4207,12 @@ def main():
         print("  [!!] not in the catalogue: %s — re-run `model-catalog` without --provider" % ", ".join(missing))
     if not models:
         print("  The catalogue holds no model from the allowed services, so there is nothing to plan.")
+        # rig-model-2026-09-30-paid-money-is-spent-only-by-an-explicit-last-rung: an empty free catalogue is an
+        # alert, never a reason to plan with what is left. The lanes are not touched.
+        print("  [!!] no free model for any lane: check the catalogue/probe")
+        if args.write:
+            notify_warn("model-plan: no free model for any lane: check the catalogue/probe. Every lane was left "
+                        "as it was, and nothing was moved onto a paid provider.", "no-free-model")
         return 1
     print()
 
@@ -4058,6 +4251,18 @@ def main():
                                  timeout=args.probe_timeout, force=args.reprobe,
                                  scorer=scorer, score_top=args.score_top,
                                  usage_now=usage_now, heads_taken=HEADS_TAKEN)
+        # rig-model-2026-09-30-paid-money-is-spent-only-by-an-explicit-last-rung >>
+        # No free model to lead this lane: that is a fault in what the planner can see (catalogue, probes),
+        # not a reason to spend money. The lane is not put in the plan at all, so the write leaves its rows
+        # exactly as they are, and the run says so.
+        sentence = no_free_head(name, tier, models, picked, pol)
+        if sentence:
+            NO_FREE_LANES[name] = sentence
+            print("   [!!] %s" % sentence)
+            print("   the lane is left as it is; %s was not planned this run" % name)
+            print()
+            continue
+        # << rig-model-2026-09-30-paid-money-is-spent-only-by-an-explicit-last-rung
         plan[name] = picked
         # agent-lanes-survive-one-provider >>
         if name in AGENT_LANES and picked:
@@ -4111,6 +4316,29 @@ def main():
                 reliab(), money, latency_text(m)))    # the-planner-reads-a-heads-latency-tail
         print()
 
+    # rig-model-2026-09-30-paid-money-is-spent-only-by-an-explicit-last-rung >>
+    # The queue. Built from the marked providers' models alone, in the configured order, and never verified
+    # with a live call: a probe of a pay-as-you-go model is a small purchase, and nothing is sold here without
+    # the ladder asking for it.
+    lc_note = ""
+    if LAST_CHANCE is not None and last_chance_baskets(pol) and (not args.tier or args.tier == LAST_CHANCE_LANE):
+        print("== %s  (queue: %s; request %d tokens; not probed - a probe would spend money)"
+              % (LAST_CHANCE_LANE, ", ".join(last_chance_baskets(pol)),
+                 int(last_chance_tier(pol)["request_tokens"])))
+        queue_rows = plan_last_chance(lc_models, pol)
+        if queue_rows:
+            plan[LAST_CHANCE_LANE] = queue_rows
+            for n, m in enumerate(queue_rows):
+                print("   %s %-40s %-16s (place %d in the queue)"
+                      % ("first   " if n == 0 else "then %-3d" % n, m["id"][:40], m["provider"],
+                         (LAST_CHANCE.rank_of(m["provider"], pol, last_chance_registry()) or 0) + 1))
+        else:
+            lc_note = ("the last-chance queue (%s) has no tool-capable model that passes the lane's conditions "
+                       "at %d tokens - the lane will not exist and the ladder ends at plan-paid"
+                       % (", ".join(last_chance_baskets(pol)), int(last_chance_tier(pol)["request_tokens"])))
+            print("   [!!] %s" % lc_note)
+        print()
+    # << rig-model-2026-09-30-paid-money-is-spent-only-by-an-explicit-last-rung
     # agent-lanes-survive-one-provider >>
     if LANE_SUMMARY:
         print("Agent lane heads (lead penalty 0 = passes every condition to lead; real latency from the "
@@ -4199,6 +4427,20 @@ def main():
         if empty:
             print("  [!!] %d tier(s) would have no head: %s" % (len(empty), ", ".join(sorted(empty))))
             return 1
+        # rig-model-2026-09-30-paid-money-is-spent-only-by-an-explicit-last-rung >>
+        if NO_FREE_LANES:
+            for lane, sentence in sorted(NO_FREE_LANES.items()):
+                print("  [!!] %s" % sentence)
+            print("  [!!] %d lane(s) have no free model and would be left as they are" % len(NO_FREE_LANES))
+            return 1
+        stray = last_chance_violations(live, pol)
+        if stray:
+            for lane, model in stray[:10]:
+                print("  [!!] %s serves %s, a last-chance provider outside the last-chance lane" % (lane, model))
+            print("  [!!] %d deployment(s) break the last-chance rule; `last-chance-scrub` removes them"
+                  % len(stray))
+            return 1
+        # << rig-model-2026-09-30-paid-money-is-spent-only-by-an-explicit-last-rung
         if no_key:
             print("  [!!] %d deployment(s) read a key that is in no environment - `model-plan --apply "
                   "--write` removes them" % len(no_key))
@@ -4227,8 +4469,14 @@ def main():
     # including the ones later banned by measurement. 24 runs produced 790 blocks under 96 names.
     fb_pattern = re.compile(r"^(%s)-fb\d+$" % "|".join(re.escape(a) for a in plan)) if plan else None
 
+    # The queue's rows are this file's whenever it plans the whole config: a queue that was unmarked (or has
+    # no model left) must lose its rows, not keep the ones a previous run wrote.
+    owns_queue = (not args.tier) or args.tier == LAST_CHANCE_LANE
+
     def ours(alias):
         alias = str(alias or "")
+        if owns_queue and LAST_CHANCE is not None and LAST_CHANCE.base_lane(alias) == LAST_CHANCE_LANE:
+            return True
         return alias in plan or bool(fb_pattern and fb_pattern.match(alias))
 
     entries = [e for e in (cfg.get("model_list") or []) if not ours(e.get("model_name"))]
@@ -4254,6 +4502,12 @@ def main():
         # `paid: opencode-go` was false and every call to it answered `Go usage limit exceeded`.
         picked = twin_first(picked, {"planned": [m for m in models if not m.get("_purse_spent")]})
         pin = pinned_head(alias, entries)
+        # rig-model-2026-09-30-paid-money-is-spent-only-by-an-explicit-last-rung: a pin may reorder, and it
+        # may not put a last-chance provider into a lane that is not the queue.
+        if pin and alias != LAST_CHANCE_LANE and last_chance_violations(
+                {"model_list": [dict(pin, model_name=alias)]}, pol):
+            print("   pin %s refused: %s is a last-chance provider" % (alias, pin.get("model_name")))
+            pin = None
         # The pin is refused here rather than inside `pinned_head`, because that function reads
         # POLICY_CACHE - empty at import, filled later - and the guard silently never fired.
         # A pin may reorder; it may not admit. Measured: `code` and `reasoning` are headed by a route
@@ -4313,7 +4567,15 @@ def main():
     # A planner that planned nothing must not write. On a host with no measurements every tier reports
     # "0 models pass the conditions", and writing that emptied a working config: every request answered
     # `Invalid model`. If nothing was planned for any alias, the existing config is better than ours.
-    planned = [alias for alias, picked in plan.items() if picked]
+    planned = [alias for alias, picked in plan.items()
+               if picked and (alias != LAST_CHANCE_LANE or args.tier == LAST_CHANCE_LANE)]
+    # rig-model-2026-09-30-paid-money-is-spent-only-by-an-explicit-last-rung: one warn notice per run that
+    # left a lane alone, on the write path only (a bare --apply is a preview and stays quiet).
+    if NO_FREE_LANES and args.write:
+        notify_warn("model-plan: no free model for lane %s: check the catalogue/probe. %s left as %s "
+                    "was, and nothing was moved onto a paid provider."
+                    % (", ".join(sorted(NO_FREE_LANES)), "It was" if len(NO_FREE_LANES) == 1 else "They were",
+                       "it" if len(NO_FREE_LANES) == 1 else "they"), "no-free-model")
     if not planned:
         print("Nothing was planned for any tier: no ratings, no measurements, or every candidate is denied.")
         print("The config is left exactly as it was. `model-bootstrap` writes a starter one from what the")
@@ -4460,6 +4722,9 @@ def main():
     if chain_deadline_hooked(cfg):                # a-chain-has-no-wall-clock
         print("   %s added to litellm_settings.callbacks: a request stops opening links once its chain "
               "budget is spent" % CHAIN_DEADLINE_CALLBACK)
+    if last_chance_hooked(cfg):                   # rig-model-2026-09-30-paid-money-is-spent-only-by-an-explicit-last-rung
+        print("   last_chance_gate.handler added FIRST in litellm_settings.callbacks: only the ladder's key "
+              "may call the last-chance lane")
     mirrored = local_context_fallbacks(cfg)
     if mirrored:
         print("   ollama: context_window_fallbacks mirror the ordinary chain for %s - an oversize prompt "
@@ -4495,7 +4760,8 @@ def main():
     lanes = set(plan) | set(pol.get("tiers") or {})
     served_before = {str(e.get("model_name")) for e in (before.get("model_list") or [])}
     served_after = {str(e.get("model_name")) for e in (cfg.get("model_list") or [])}
-    emptied = sorted(name for name in lanes if name in served_before and name not in served_after)
+    emptied = sorted(name for name in lanes if name in served_before and name not in served_after
+                     and name != LAST_CHANCE_LANE)
     if emptied:
         print("  [!!] refusing to write: %d lane(s) would be left with no deployment at all: %s"
               % (len(emptied), ", ".join(emptied)))
@@ -4546,6 +4812,48 @@ def main():
             pass
         return 1
 
+    # rig-model-2026-09-30-paid-money-is-spent-only-by-an-explicit-last-rung >>
+    # The invariant, checked on the file about to be written and not on the plan that was meant to produce
+    # it: a marked provider appears in no lane but `last-chance`. Rows of a lane this run left alone (no free
+    # model) or of a hand-written alias are taken out first, with a line saying so; anything still standing
+    # in a lane THIS run planned means a pass above put it there, and that write is refused.
+    stray = last_chance_violations(cfg, pol)
+    if stray:
+        replanned = set(plan)
+        mine = [row for row in stray if LAST_CHANCE.base_lane(row[0]) in replanned]
+        if not mine:
+            removed = LAST_CHANCE.scrub(cfg, pol, lambda params: baskets_of_entry(params, pol),
+                                        last_chance_registry())
+            print("   %d last-chance deployment(s) taken out of lanes they may not be in: %s"
+                  % (len(removed), ", ".join("%s (%s)" % row for row in removed[:6])
+                     + (" ..." if len(removed) > 6 else "")))
+            stray = last_chance_violations(cfg, pol)
+            # A lane whose every row was a marked provider's would vanish with them: that is an outage, so
+            # it is a refusal too (the same rule as the emptied-lane guard above).
+            served_now = {str(e.get("model_name")) for e in (cfg.get("model_list") or [])}
+            vanished_lanes = sorted(n for n in lanes if n in served_before and n not in served_now
+                                    and n != LAST_CHANCE_LANE)
+            if vanished_lanes:
+                print("  [!!] refusing to write: taking the last-chance deployments out would leave %s with "
+                      "no deployment at all" % ", ".join(vanished_lanes))
+                notify_warn("model-plan refused a write: removing last-chance deployments would leave %s "
+                            "with no deployment. The previous config is still live."
+                            % ", ".join(vanished_lanes), "last-chance-write-refused")
+                return 1
+        if stray:
+            print("  [!!] refusing to write: %d last-chance deployment(s) sit in a lane other than "
+                  "`last-chance`:" % len(stray))
+            for lane, model in stray[:10]:
+                print("       %s: %s" % (lane, model))
+            print("  [!!] the live config is unchanged and the proxy was not restarted. A last-chance "
+                  "provider is pay-as-you-go money; only the worker ladder's last rung may spend it.")
+            notify_warn("model-plan refused to write a config that puts last-chance provider(s) in %s. "
+                        "The previous config is still live."
+                        % ", ".join(sorted({LAST_CHANCE.base_lane(row[0]) for row in stray})),
+                        "last-chance-write-refused")
+            return 1
+    # << rig-model-2026-09-30-paid-money-is-spent-only-by-an-explicit-last-rung
+
     text = yaml.safe_dump(cfg, allow_unicode=True, sort_keys=False)
     yaml.safe_load(text)          # refuse to produce something the proxy cannot parse
     proposed = CONFIG + ".proposed"
diff --git a/devtools-stacks/litellm/model-usage-json b/devtools-stacks/litellm/model-usage-json
index f5cb674..251a26f 100644
--- a/devtools-stacks/litellm/model-usage-json
+++ b/devtools-stacks/litellm/model-usage-json
@@ -514,6 +514,45 @@ room_share_columns = ("total", "room", "bridge", "healthcheck", "other")
 room_share_hour = rows_of(ROOM_SHARE_SQL % 1, room_share_columns)
 room_share_day = rows_of(ROOM_SHARE_SQL % 24, room_share_columns)
 
+# rig-model-2026-09-30-paid-money-is-spent-only-by-an-explicit-last-rung, item 6: what the last-chance queue
+# has spent, per room and per provider, and the rung that put the room there. Additive (docs/contract.md
+# section 2, no version bump). A room's rows are found by the `room` and `rung` fields of the
+# `x-litellm-spend-logs-metadata` header the ladder's switch sends (`rigcore.gateway.spend_metadata`);
+# `model_group LIKE 'last-chance%%'` is the lane and its `-fbN` links. `custom_llm_provider` is the LiteLLM
+# prefix (`openrouter`), which the panel matches against the registry id and allowance of each card.
+LAST_CHANCE_SQL = """
+SELECT coalesce(nullif(metadata->'spend_logs_metadata'->>'room',''), nullif(metadata->>'room',''), '?') AS room,
+       coalesce(nullif(custom_llm_provider,''), 'unknown') AS provider,
+       coalesce(nullif(metadata->'spend_logs_metadata'->>'rung',''), nullif(metadata->>'rung',''), '') AS rung,
+       count(*) AS calls,
+       coalesce(sum(prompt_tokens), 0) AS tok_in,
+       coalesce(round(sum(spend)::numeric, 5), 0) AS spend
+FROM "LiteLLM_SpendLogs"
+WHERE model_group LIKE 'last-chance%%'
+  AND "startTime" > (now() AT TIME ZONE 'UTC') - interval '%d hours'
+GROUP BY 1, 2, 3
+ORDER BY spend DESC
+LIMIT 40;
+"""
+LAST_CHANCE_COLUMNS = ("room", "provider", "rung", "calls", "tok_in", "spend")
+
+
+def last_chance_section(rules):
+    """usage.json `last_chance`: the queue as the policy has it, and the spend of the last day and week."""
+    def rows(hours):
+        out = rows_of(LAST_CHANCE_SQL % hours, LAST_CHANCE_COLUMNS)
+        for row in out:
+            row["spend"] = float(row.get("spend") or 0)
+        return out
+    queue = []
+    for basket, value in (rules.get("last_chance") or {}).items():
+        if value in (False, None, 0):
+            continue
+        order = value if isinstance(value, int) and not isinstance(value, bool) else None
+        queue.append({"provider": str(basket), "order": order})
+    queue.sort(key=lambda row: (row["order"] is None, row["order"] or 0, row["provider"]))
+    return {"queue": queue, "day": rows(24), "week": rows(168)}
+
 snapshot = {
     "version": CONTRACT_VERSION,
     "written": int(time.time()),
@@ -523,6 +562,7 @@ snapshot = {
     "hour": {"rows": hour, "totals": totals(hour)},
     "day": {"rows": day, "totals": totals(day)},
     "room_share": {"hour": room_share(room_share_hour), "day": room_share(room_share_day)},
+    "last_chance": last_chance_section(rules),
     "allowances": allowances(rules),
     "cooldowns": router_cooldowns(),
     "limits": {
diff --git a/devtools-stacks/litellm/provider-apply b/devtools-stacks/litellm/provider-apply
index e708ca2..37103be 100755
--- a/devtools-stacks/litellm/provider-apply
+++ b/devtools-stacks/litellm/provider-apply
@@ -346,6 +346,51 @@ def set_paid(provider, item, on, usd_day):
     return "; ".join(notes)
 
 
+def set_last_chance(provider, item, on, order):
+    """Mark a provider as a last-chance one (or clear the mark), with its place in the queue.
+
+    rig-model-2026-09-30-paid-money-is-spent-only-by-an-explicit-last-rung. The policy holds
+    `last_chance: {basket: order}`; `model-plan` builds the lane `last-chance` from it, in that order, and
+    keeps the provider out of every other lane. An entry that is switched off stays as `false`, the way
+    `paid:` does, so the file remembers it was there. With no number the provider goes to the back of the
+    queue. Returns a sentence for the result line, which is what the panel shows after the save.
+    """
+    basket = item.get("allowance") or provider
+    text = io.open(POLICY, encoding="utf-8").read()
+    try:
+        import yaml as _yaml
+        current = (_yaml.safe_load(text) or {}).get("last_chance") or {}
+    except Exception:                                             # noqa: BLE001
+        current = {}
+    taken = {b: v for b, v in current.items() if isinstance(v, int) and not isinstance(v, bool) and v > 0}
+    if on and order is None:
+        order = (max(taken.values()) + 1) if taken else 1
+    value = str(int(order)) if on else "false"
+    entry = "  %s: %s   %s %s\n" % (basket, value, MARK, datetime.date.today().isoformat())
+    block = re.search(r"^last_chance:\n((?:  .*\n|\n)*)", text, re.M)
+    if block:
+        body = block.group(1)
+        if re.search(r"^  %s:" % re.escape(basket), body, re.M):
+            body = re.sub(r"^  %s:.*$" % re.escape(basket), entry.rstrip("\n"), body, count=1, flags=re.M)
+        else:
+            body = body.rstrip("\n") + "\n" + entry
+        text = text.replace(block.group(0), "last_chance:\n" + body, 1)
+    else:
+        text = (text.rstrip("\n") + "\n\n"
+                "# Providers whose money is spent only by the worker ladder's last rung: the lane `last-chance`,\n"
+                "# tried in this order (1 first), and the provider appears in no other lane. Written from the\n"
+                "# panel next to the switch that made it necessary.\n"
+                "last_chance:\n" + entry)
+    refused = policy_write(text, "last-chance")
+    if refused:
+        return refused
+    if not on:
+        return "last chance: OFF for %s" % basket
+    same = sorted(b for b, v in taken.items() if v == int(order) and b != basket)
+    return ("last chance: ON for %s, place %d in the queue%s"
+            % (basket, int(order), (" (same place as %s: ties go by name)" % ", ".join(same)) if same else ""))
+
+
 def plan_check():
     """What the planner would do, without writing anything."""
     result = subprocess.run(["bash", "-c", "set -a; . /etc/litellm/.env; set +a; model-plan --apply"],
@@ -528,6 +573,8 @@ def policy_forget(basket):
             note = "dropped from %s" % section
         elif section == "paid" and re.match(r"^  %s:\s" % re.escape(basket), bare):
             note = "dropped from paid"
+        elif section == "last_chance" and re.match(r"^  %s:\s" % re.escape(basket), bare):
+            note = "dropped from last_chance"
         if not note:
             out.append(line)
             continue
@@ -980,6 +1027,21 @@ def handle(path, known, caps_spec, dry_run):
         else:
             out["did"].append(set_paid(provider, item, bool(request["paid"]), usd))
 
+    # ---- the last-chance mark, when the request carries it (`last_chance` is a switch: false is a value)
+    if "last_chance" in request:
+        order = request.get("last_chance_order")
+        try:
+            order = int(order) if order not in (None, "") else None
+        except (TypeError, ValueError):
+            return {"ok": False, "error": "last_chance_order is not a number"}
+        if order is not None and not 1 <= order <= 99:
+            return {"ok": False, "error": "last_chance_order must be between 1 and 99"}
+        if dry_run or action == "check":
+            out["did"].append("would mark last chance %s%s" % (
+                "ON" if request["last_chance"] else "off", (", place %d" % order) if order else ""))
+        else:
+            out["did"].append(set_last_chance(provider, item, bool(request["last_chance"]), order))
+
     # ---- the route: asked before the slow steps below, so a missing name or a refusing provider is known
     # first. Never on a dry run; on a check it is only a real request when nothing was left unwritten.
     if not dry_run:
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
