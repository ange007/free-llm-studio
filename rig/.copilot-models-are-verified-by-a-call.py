#!/usr/bin/env python3
"""Copilot models are placed only after a call has shown the plan allows them: the gateway (LXC 104) half and the
panel page (LXC 109) half.

rig-model-2026-10-04-copilot-models-are-verified-by-a-call. `/models` lists kimi-k3, gpt-5-mini and gpt-4.1 alike
(`policy.state: enabled`, no billing), and on the free_limited_copilot plan the first two answer "The requested
model is not supported." (measured 2026-10-04). So `lead` and `last-chance` pointed at models the plan refuses.
What changes:

  gateway (104)   /etc/litellm/copilot_quota.py        + usability verdicts: ONE tiny probe per model (max_tokens 8,
                                                         LiteLLM's own provider), kept per sku and month in
                                                         /var/lib/litellm/copilot-verdicts.json with a note beside
                                                         it; best first, until two are usable, at most 5 per month,
                                                         from the rig's share of the quota
                  /usr/local/bin/model-plan             + `last_hope_verified`: Copilot is placed (lead, last-chance)
                                                         only through models with a usable verdict; none usable ->
                                                         Copilot is left out and the reason is printed
                  /usr/local/bin/provider-state         + `quota.models` {usable, refused} on the Copilot row
  devtools (109)  /usr/local/share/review-panel/pages/providers.html   one line on the card: usable / refused models
                  (rigcore's `plan_models` is installed by devtools-stacks/rig-core/install, not here)

providers.yaml is not touched: the probe budget and the number of usable models are constants of
copilot_quota.py, and the owner's reserve is the key that was already there.

Each file is patched by exact context from the unified diff below, taken against the repo at `BASE`. The live md5
is printed against BASE's: a file that drifted is patched only if every hunk's context is still there, and a miss
exits non-zero having written nothing. Nothing is restarted here; the operator's commands are printed at the end.

Usage:  python3 this.py [--host gateway|devtools] [--root DIR] [--apply]
        no --apply: report only; nothing is written. --root prefixes every path, for a rehearsal on a copy.
Idempotent: a second run says "already installed". Every file it replaces keeps a .bak-copilot-verified-by-a-call
copy beside it; Python and JSON are parsed before anything is written.
"""
import argparse
import ast
import hashlib
import io
import os
import shutil
import sys

SLUG = "copilot-verified-by-a-call"
BASE = "8c9f93c"
# repo path -> (live path, md5 at BASE, md5 after the patch is applied to BASE)
HOSTS = {
    "gateway": {
        "devtools-stacks/litellm/copilot_quota.py": ("/etc/litellm/copilot_quota.py", "fc0447776577bb37f6378cbca22b1a3d:216a1af73482cad8650a525d4dcac27a"),
        "devtools-stacks/litellm/model-plan": ("/usr/local/bin/model-plan", "35f260a79eb203d6edf621778b273273:a261a6c2809a9ecde13592b3060d1616"),
        "devtools-stacks/litellm/provider-state": ("/usr/local/bin/provider-state", "5fdd0907a07b8c8cc10792921f3707b8:a8b8f112334c604c0568cc73cdd63cbc"),
    },
    "devtools": {
        "devtools-stacks/review-panel/pages/providers.html": (
            "/usr/local/share/review-panel/pages/providers.html", "296f8418d1ab39688195d7ad79b064fb:8258cd8f7f763dd803af856ba2ffa427"),
    },
}

STEPS = {"gateway": """
Installed on the gateway. Next, as root on the gateway (104), in this order. Nothing before step 3 changes routing.
Each step reads the quota first; the probes spend at most 5 of the month's requests, from the rig's share only.

  1. provider-discover github_copilot --write          # refresh the account's models (no Copilot request is spent)
  2. model-plan --apply                                # preview. It asks one tiny question per model it would
                                                       # place (best first, until two answer) and prints
                                                       # "copilot refused on <sku>: ..." for the ones the plan
                                                       # refuses; read `== lead` and `== last-chance`
  3. model-plan --apply --write                        # installs the lanes (verdicts are kept, nothing is asked
                                                       # again) and reloads litellm
  4. python3 /etc/litellm/copilot_quota.py             # the plan and the verdicts, read-only
  5. provider-state                                    # providers-state.json gets `quota.models` for the panel card
""", "devtools": """
Installed on the devtools host. The line appears once rigcore carries `plan_models`
(python3 devtools-stacks/rig-core/install --ref <sha> --source-tar -) and `provider-state` (gateway, step 5) has
written `quota.models`; the mirror carries it in about two minutes.
"""}

DIFF = r'''diff --git a/devtools-stacks/litellm/copilot_quota.py b/devtools-stacks/litellm/copilot_quota.py
index 1372d05..a15549c 100644
--- a/devtools-stacks/litellm/copilot_quota.py
+++ b/devtools-stacks/litellm/copilot_quota.py
@@ -46,6 +46,11 @@ PLAN_DEFAULTS = (("free", 200), ("pro_plus", 1500), ("proplus", 1500), ("enterpr
 UNKNOWN_PLAN = 200
 DAY = 86400
 
+# Which models the plan lets the rig call: see "usability verdicts" below.
+VERDICT_FILE = os.environ.get("COPILOT_VERDICTS", "/var/lib/litellm/copilot-verdicts.json")
+PROBES_PER_MONTH = 5             # tiny calls the rig may spend on finding out, per sku and month
+USABLE_WANTED = 2                # usable models that end the search: `lead` takes two, `last-chance` needs one
+
 
 def reserve(policy=None):
     """The owner's reserve as a share in [0, 0.9]: the policy's `copilot_owner_reserve`, else OWNER_RESERVE.
@@ -245,3 +250,139 @@ def credentials():
             raise RuntimeError("LiteLLM's Authenticator could not give a token: %s" % done.stderr.strip()[-160:])
         data = json.loads(done.stdout.strip().splitlines()[-1])
     return data["key"], (data.get("base") or "https://api.githubcopilot.com"), data.get("headers") or {}
+
+
+# ----------------------------------------------------------------------------------- usability verdicts
+# `/models` does not say which models a plan may call: measured 2026-10-04 on `free_limited_copilot`, kimi-k3,
+# gpt-5-mini and gpt-4.1 all read `policy.state: enabled`, `model_picker_enabled: false`, no `billing`, and
+# the first two answer "The requested model is not supported." while gpt-4.1 answers. Only a call tells, and a
+# call spends the month's 200 chat requests, shared with the owner's editor. So a verdict per model is kept in
+# ONE file (VERDICT_FILE) and asked for with ONE tiny call (max_tokens 8, through LiteLLM's own provider),
+# only for a model placement would use, best first, until USABLE_WANTED are known, at most PROBES_PER_MONTH
+# calls per sku and month, and only while the rig's share of the quota (above the owner's reserve) lasts.
+# "not supported" is a verdict (refused); an answer is a verdict (usable); anything else - 429, a timeout - is
+# no verdict, and the model is asked again on a later run. The record is dropped when the sku changes or the
+# month resets. `model-plan` is the caller: it places only the usable ones.
+NOT_SUPPORTED = ("requested model is not supported", "model_not_supported")
+WHY_FILE = """Which GitHub Copilot models this plan lets the rig call, one verdict per model (copilot_quota.py).
+
+Why it exists: Copilot's /models lists a model as enabled that the plan refuses with "The requested model is not
+supported." (measured 2026-10-04 on free_limited_copilot: kimi-k3 and gpt-5-mini refused, gpt-4.1 answers, and
+/models reads the same for all three). Only a call tells, and a call spends the month's few chat requests shared
+with the owner's editor - so each model is asked once (max_tokens 8), the answer is kept until the sku changes
+or the month resets, and at most 5 calls are spent per sku and month. model-plan places only usable models.
+Delete this file to ask again; nothing else needs to be told.
+"""
+
+
+def classify(ok, error=""):
+    """True (the model answered), False (this plan refuses it) or None (no verdict: 429, timeout, anything)."""
+    if ok:
+        return True
+    text = str(error or "").lower()
+    return False if any(mark in text for mark in NOT_SUPPORTED) else None
+
+
+def _fresh(sku, period):
+    return {"sku": sku, "period": period, "probes": 0, "models": {}}
+
+
+def read_verdicts(sku, period, path=None):
+    """The record for this sku and month; a fresh one when the file is absent, unreadable, or of another sku
+    or month (the plan changed or the allowance renewed, so nothing it said holds)."""
+    try:
+        with open(path or VERDICT_FILE, encoding="utf-8") as handle:
+            data = json.load(handle)
+    except Exception:                                           # noqa: BLE001
+        return _fresh(sku, period)
+    if (not isinstance(data, dict) or data.get("sku") != sku or data.get("period") != period
+            or not isinstance(data.get("models"), dict)):
+        return _fresh(sku, period)
+    data["probes"] = int(data.get("probes") or 0)
+    return data
+
+
+def write_verdicts(record, path=None):
+    """Atomic, with the note on why the file exists beside it. A refusal to write is not an error: the
+    verdicts are asked for again."""
+    path = path or VERDICT_FILE
+    try:
+        os.makedirs(os.path.dirname(path), exist_ok=True)
+        tmp = path + ".tmp"
+        with open(tmp, "w", encoding="utf-8") as handle:
+            json.dump(record, handle, indent=1, sort_keys=True)
+        os.replace(tmp, path)
+        why = os.path.splitext(path)[0] + ".why.txt"
+        if not os.path.exists(why):
+            with open(why, "w", encoding="utf-8") as handle:
+                handle.write(WHY_FILE)
+        return True
+    except Exception:                                           # noqa: BLE001
+        return False
+
+
+def probe_call(model, timeout=45):
+    """`(ok, error)` of ONE call with max_tokens 8 to `github_copilot/<model>` through LiteLLM's own provider,
+    in the LiteLLM venv's interpreter. The error is cut short and goes only to `classify`, never to a log."""
+    code = ("import json, litellm\n"
+            "try:\n"
+            "    litellm.completion(model=%r, messages=[{'role': 'user', 'content': 'ok'}], max_tokens=8, timeout=%d)\n"
+            "    print(json.dumps({'ok': True}))\n"
+            "except Exception as error:\n"
+            "    print(json.dumps({'ok': False, 'error': (type(error).__name__ + ': ' + str(error))[:300]}))\n"
+            % ("github_copilot/" + model, timeout))
+    try:
+        done = subprocess.run([LITELLM_PYTHON, "-c", code], capture_output=True, text=True, timeout=timeout + 30)
+        said = json.loads(done.stdout.strip().splitlines()[-1])
+        return bool(said.get("ok")), said.get("error") or ""
+    except Exception as error:                                  # noqa: BLE001 - no verdict
+        return False, type(error).__name__
+
+
+def verified(models, answer, path=None, now=None):
+    """`(usable, refused, unknown)` for the model ids given best first, probing only what is missing.
+
+    Walks the list, asking for a verdict only while fewer than USABLE_WANTED are usable, the month's
+    PROBES_PER_MONTH are not spent, and the rig's share still has a request in it (`answer["usable"]` less
+    the calls made in this run, whose cost the cached token does not show yet). No answer (no token): nothing
+    is asked and nothing is usable. A model with no verdict is `unknown`."""
+    models = list(models)
+    if not answer or not answer.get("sku"):
+        return [], [], models
+    now = time.time() if now is None else now
+    record = read_verdicts(answer["sku"], answer.get("reset"), path)
+    made = 0
+    for model in models:
+        if sum(1 for m in models if (record["models"].get(m) or {}).get("usable")) >= USABLE_WANTED:
+            break
+        if model in record["models"]:
+            continue
+        if (record["probes"] >= PROBES_PER_MONTH or answer.get("spent")
+                or int(answer.get("usable") or 0) - made < 1):
+            continue
+        record["probes"] += 1
+        made += 1
+        verdict = classify(*probe_call(model))
+        if verdict is not None:
+            record["models"][model] = {"usable": verdict, "at": int(now)}
+        write_verdicts(record, path)         # the spend is written down before the next call can be made
+    known = record["models"]
+    return ([m for m in models if (known.get(m) or {}).get("usable")],
+            [m for m in models if m in known and not known[m]["usable"]],
+            [m for m in models if m not in known])
+
+
+def verdict_summary(answer, path=None):
+    """`{"usable": [...], "refused": [...]}` of what has been asked on this plan this month, for the panel
+    card. Reads only - no call is ever made here."""
+    if not answer or not answer.get("sku"):
+        return {"usable": [], "refused": []}
+    known = read_verdicts(answer["sku"], answer.get("reset"), path)["models"]
+    return {"usable": sorted(m for m, v in known.items() if v.get("usable")),
+            "refused": sorted(m for m, v in known.items() if not v.get("usable"))}
+
+
+if __name__ == "__main__":
+    # Shows the plan and the verdicts; it never makes a call.
+    plan = summary()
+    print(json.dumps({"plan": plan, "verdicts": verdict_summary(plan)}, indent=1, sort_keys=True))
diff --git a/devtools-stacks/litellm/model-plan b/devtools-stacks/litellm/model-plan
index 755eb3a..98e6b3b 100644
--- a/devtools-stacks/litellm/model-plan
+++ b/devtools-stacks/litellm/model-plan
@@ -1631,6 +1631,7 @@ def plan_last_chance(marked, pol, hope=()):
     for row in hopeful:
         weighted_score(row, tier.get("want") or "quality", tier, LAST_CHANCE_LANE)
     hopeful = sorted(hopeful, key=lambda row: stable_key(row, LAST_CHANCE_LANE))
+    hopeful = last_hope_verified(hopeful, pol, LAST_CHANCE_LANE)
     hopeful = hopeful[:int(pol.get("last_hope_per_lane") or LAST_HOPE_PER_LANE)]
     place = next((n for n, row in enumerate(picked) if not LAST_CHANCE.row_is_free(row)), len(picked))
     return picked[:place] + hopeful + picked[place:]
@@ -1825,6 +1826,7 @@ def plan_lead(free_pool, marked_pool, pol, hope=()):
         elif row["_lead_rating"] is not None and row["_lead_rating"] >= float(tier.get("min_quality") or 0):
             tail.append(row)
     tail.sort(key=lambda row: (-row["_lead_rating"], -int(row.get("context") or 0), str(row.get("id") or "")))
+    tail = last_hope_verified(tail, pol, LEAD_LANE)
     return chain + [row for row in tail[:int(pol.get("last_hope_per_lane") or LAST_HOPE_PER_LANE)]
                     if (str(row.get("provider") or ""), str(row.get("id") or "")) not in seen]
 # << rig-model-2026-10-04-a-presiding-service-for-planning-and-review
@@ -1878,6 +1880,28 @@ def last_hope_capacity(prov, row, pol):
     if not answer:
         return None
     return COPILOT.per_day_for(answer, row.get("premium_multiplier"))
+
+
+def last_hope_verified(rows, pol, lane):
+    """`rows` (a lane's last-hope candidates, best first) without the Copilot models this plan refuses or has
+    not been shown to allow. `/models` cannot tell them apart (kimi-k3 and gpt-5-mini read like gpt-4.1 and the
+    free plan answers "The requested model is not supported."), so `copilot_quota.verified` asks - one tiny
+    call per model, best first, only until two are usable, kept for the sku and the month - and what it
+    refused or could not ask is said here. Rows of any other provider pass untouched."""
+    mine = [row for row in rows if str(row.get("provider") or "") == "github_copilot"]
+    if COPILOT is None or not mine:
+        return rows
+    answer = COPILOT.summary(pol)
+    usable, refused, unknown = COPILOT.verified([str(row.get("id")) for row in mine], answer)
+    sku = (answer or {}).get("sku") or "no token"
+    if refused:
+        print("   %s: copilot refused on %s: %s" % (lane, sku, ", ".join(refused)))
+    if unknown and len(usable) < COPILOT.USABLE_WANTED:       # beyond that, the rest are simply not needed
+        print("   %s: copilot not verified (probe budget, quota or no answer): %s" % (lane, ", ".join(unknown)))
+    if not usable:
+        print("  [!!] %s: no Copilot model is usable on %s - Copilot is left out" % (lane, sku))
+    return [row for row in rows if str(row.get("provider") or "") != "github_copilot"
+            or str(row.get("id")) in usable]
 # << rig-model-2026-10-04-github-copilot-last-hope
 
 
diff --git a/devtools-stacks/litellm/provider-state b/devtools-stacks/litellm/provider-state
index 4454938..c1c5ad3 100755
--- a/devtools-stacks/litellm/provider-state
+++ b/devtools-stacks/litellm/provider-state
@@ -137,13 +137,14 @@ def copilot_quota():
         import yaml
         policy = yaml.safe_load(io.open(POLICY, encoding="utf-8").read()) or {}
         answer = module.summary(policy, persist=True)
+        models = module.verdict_summary(answer)      # which models this plan allows: read from a file, no call
     except Exception:                                             # noqa: BLE001 - the card shows no quota
         return None
     if not answer:
         return None
     keep = ("sku", "source", "total", "left", "reserve", "usable", "per_day", "days_left", "reset", "spent",
             "spent_until", "spent_why", "used_today", "day_budget")
-    return {key: answer.get(key) for key in keep}
+    return dict({key: answer.get(key) for key in keep}, models=models)
 
 
 def catalogue_counts():
diff --git a/devtools-stacks/review-panel/pages/providers.html b/devtools-stacks/review-panel/pages/providers.html
index 80df454..be14c4b 100644
--- a/devtools-stacks/review-panel/pages/providers.html
+++ b/devtools-stacks/review-panel/pages/providers.html
@@ -126,6 +126,7 @@ addDict({
     planLabel: "план",
     planLine: "{sku}: лишилось {usable} запитів цього місяця після резерву власника ({reserve}), близько {perDay} на день, оновлення {until}{est}",
     planEstimate: " (оцінка: токен не каже, скільки витрачено)",
+    modelsLabel: "моделі плану", modelsUsable: "доступні", modelsRefused: "план відмовляє",
     why_no_traffic: "чекає: моделі додано, але через цього провайдера ще нічого не йшло",
     why_no_key_yet: "чекає: шлюз ще не бачить ключа — додай його й натисни «зберегти»",
     why_all_failing: "не працює: {failed} із {calls} викликів провалилось",
@@ -201,6 +202,7 @@ addDict({
     planLabel: "plan",
     planLine: "{sku}: {usable} requests left this month after the owner's reserve ({reserve}), about {perDay} a day, renews {until}{est}",
     planEstimate: " (an estimate: the token does not say how much is used)",
+    modelsLabel: "plan models", modelsUsable: "usable", modelsRefused: "refused by the plan",
     why_no_traffic: "waiting: models are added, but nothing has gone through this provider yet",
     why_no_key_yet: "waiting: the gateway does not see a key yet - add one and press save",
     why_all_failing: "not working: {failed} of {calls} calls failed",
@@ -501,6 +503,16 @@ const planLine = row => {
                         est: q.source === "token" ? "" : t("planEstimate")});
 };
 
+// Which models the plan allows and which it refuses (Copilot), from the gateway's verdicts: `row.models`.
+const modelsLine = row => {
+  const m = row.models;
+  if(!m) return "";
+  const list = (names, more) => names.join(", ") + (more ? " +" + more : "");
+  return [m.usable.length ? t("modelsUsable") + ": " + list(m.usable, m.usable_more) : "",
+          m.refused.length ? t("modelsRefused") + ": " + list(m.refused, m.refused_more) : ""]
+    .filter(Boolean).join("; ");
+};
+
 // One input per name the registry lists in `env`. A name in `env_plain` (an account id, a region) is a
 // plain text box sent as typed; every other name is a secret and goes through the browser encryption.
 // Which is which is the registry's statement, never a guess from how the name looks.
@@ -708,6 +720,7 @@ const card = (row, data) => {
         "<div data-live=lines>" +
           rowLine("note", row.note && "<b>" + esc(t("stateNote")) + ":</b> " + foreign(row.note)) +
           rowLine("plan", planLine(row) && "<b>" + esc(t("planLabel")) + ":</b> " + esc(planLine(row))) +
+          rowLine("planmodels", modelsLine(row) && "<b>" + esc(t("modelsLabel")) + ":</b> " + esc(modelsLine(row))) +
           rowLine("lastsave", last && "<b>" + esc(t("lastSave")) + ":</b> " + esc(last.text), last && last.bad) +
           rowLine("source", limits.source && "<b>" + esc(t("source")) + ":</b> " + foreign(limits.source)) +
           rowLine("altbase", row.api_base_alt && "<b>" + esc(t("altBase")) + ":</b> <code>" + esc(row.api_base_alt) +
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
