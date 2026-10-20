#!/usr/bin/env python3
"""A provider is paused for the day only on what it SAID or what the owner CAPPED on a paid band - never on a declared guess (LXC 104).

Measured live 2026-10-04 ~22:40: `model-plan --apply` printed "paused until 2026-10-05: mistral - the day's allowance is spent (3046
attempts, 2909 answered)". The writer was `provider_budgets()` in model-daily-cap, which compared a day's attempts with `capacity: mistral: 2000`
in providers.yaml - a declared guess at what a free provider gives. Mistral never named its day spent (no 429 or quota body did); it answered
2909 of 3046. Every room lane lost it and became NIM-only.

Patches /usr/local/bin/model-daily-cap (a unified diff against origin/main at BASE, applied by exact context): `provider_budgets` becomes
`owner_cap_pauses` (only the owner's `paid_daily_cap` on a `paid` band), the declared token cap and the declared per-model cap no longer
park anything, and a model parks only when the limit its own provider's 429 named (`plan_limits`, `requests.day`) is reached. It also
drops the pauses the old rule already wrote into /etc/litellm/providers.yaml: an entry whose reason is exactly the sentence it wrote
("the day's allowance is spent (N attempts, M answered)"), whatever the provider; every other `paused:` entry is left as it is.

The code file is touched only when its live md5 is exactly the 'from' md5 (the live file, equal to origin/main at BASE); the 'to' md5 means
"already installed"; anything else is drift and NOTHING is written. The patched text must come out with the 'to' md5 (the repo's file)
before it is written. First backups `.bak-pause-on-evidence` are kept beside each file (code and providers.yaml); --rollback restores the
code file (the dropped pauses are not put back: they were guesses, and the old code would only write them again). Writes only with
--apply, and then holds the planner's lock (/run/model-plan.lock) for the whole run. Nothing is restarted: model-daily-cap is a timer unit.

Usage:  python3 this.py [--root DIR] [--apply] | --rollback [--apply]
"""
import argparse
import ast
import hashlib
import io
import os
import re
import shutil
import sys
import time

SLUG = "pause-on-evidence"
BASE = "9bc7fec"
# repo path -> (live path, md5 'from' = the live file now, md5 'to' = the repo's file after this change)
FILES = {
    'devtools-stacks/litellm/model-daily-cap': ('/usr/local/bin/model-daily-cap', 'a4c1fca9724b5b011af98f7270a8da3e', 'd59e2b8614db2e95602eea4394255512'),
}
POLICY = "/etc/litellm/providers.yaml"
PLAN_LOCK = "/run/model-plan.lock"
LOCK_WAIT = float(os.environ.get("PAUSE_ON_EVIDENCE_LOCK_WAIT", "1700"))   # a model-plan run takes up to 1500 s
# The one sentence the old rule wrote as an entry's reason; nothing else is matched, and no provider is named.
GUESSED = re.compile(r"^    reason: the day's allowance is spent \(\d+ attempts, \d+ answered\)\s*$")
ENTRY = re.compile(r"^  ([^\s:#]+):\s*$")

STEPS = """
Installed (under /run/model-plan.lock). Nothing to restart. As root on the gateway:
  1. grep -n "^paused:" -A12 /etc/litellm/providers.yaml          # no entry whose reason is "the day's allowance is spent (N attempts, M answered)"
  2. model-daily-cap --dry-run                                     # no "would be paused" for a provider; a model parks only on a limit its own 429 named
  3. model-plan --apply                                            # preview, writes config.yaml.proposed only
       want: no "paused until ...: <provider> - the day's allowance is spent" line, and the provider that was paused is a link of
       reasoning, code, review and plan again (the lane lists in the preview).
  4. model-plan --apply --write                                    # only when the preview is right; ends with a gateway reload
  5. run step 3 again: the same proposal (the diff against the new live config is empty).
Rollback:  python3 this.py --rollback --apply     (restores the old model-daily-cap; it will write its guessed pauses again at its next run)
"""
ROLLBACK_STEPS = """
Rolled back: the old model-daily-cap is back. Nothing to restart.
"""

DIFF = r'''diff --git a/devtools-stacks/litellm/model-daily-cap b/devtools-stacks/litellm/model-daily-cap
index 435f637..a3b5776 100644
--- a/devtools-stacks/litellm/model-daily-cap
+++ b/devtools-stacks/litellm/model-daily-cap
@@ -1,6 +1,12 @@
 #!/usr/bin/env python3
 """Count what each model spent today, park the ones that are out, and bring back the ones whose window has reset.
 
+2026-10-04 - what pauses anything is only what a provider SAID or what the owner CAPPED on a band he pays for. A limit its own 429
+named (`plan_limits`, a per-day figure) parks the model that reached it; a 402 or a quota body is `quota_gate`'s and the planner's; the
+owner's `paid_daily_cap` on a `paid` band parks that basket. A declared `capacity:` / `model_capacity:` / `provider_token_cap:` is a
+guess at what a provider gives and parks nothing: it only orders candidates and sizes probes. Measured: `capacity: 2000` paused a
+provider that had answered 2909 of 3046 attempts and had never refused one for its day.
+
 Two facts used to live only in comments. First, `model_capacity` says how many requests a day a model is good for, and
 nothing ever compared that number with reality — so Gemini's twenty-a-day was spent on benchmarking and every tier kept
 routing to it, paying a 429 per step before falling through. Second, a provider whose window is exhausted was being commented
@@ -739,17 +745,58 @@ def refusal_storms(policy_text, today, dry_run=False):
     return changed, notes
 
 
-def provider_budgets(policy_text, today, dry_run=False):
-    """Park a whole basket whose shared daily allowance is spent. Returns (text, notes).
+def owner_cap_reason(basket, attempts, answered, policy):
+    """Why a whole basket is paused for the day by the owner's own cap, or "" when it is not.
 
-    OpenRouter's free tier is one allowance across every `:free` model, not a number per model - which is
-    why a per-model cap could never see it. `capacity[basket]` is where that number already lives.
+    The one declared number that may pause a provider: `paid_daily_cap[basket]`, a setting the owner wrote for a
+    band he PAYS for (`paid[basket]` true) to bound what it costs. `capacity:` is not that: it is a guess at what a
+    provider gives, and a guess never pauses anything - measured 2026-10-04, a `capacity` of 2000 a day paused a
+    provider that had answered 2909 of 3046 attempts and never once said its day was spent, and the lanes lost it.
+    What a provider says (a 402, a quota body, a limit its 429 named) is read from the provider: `quota_gate`,
+    `plan_limits`, and `day_limit_reached` below.
     """
+    cap = (policy.get("paid_daily_cap") or {}).get(basket)
+    if not (policy.get("paid") or {}).get(basket) or not isinstance(cap, int) or isinstance(cap, bool) or cap <= 0:
+        return ""
+    if attempts < cap:
+        return ""
+    return "the owner's daily cap on this paid band is reached (%d attempts, %d answered, cap %d)" % (attempts, answered, cap)
+
+
+def day_limit_reached(used, limit):
+    """True when `used` requests today reach a per-day limit the provider itself named (a positive `requests.day`)."""
+    return isinstance(limit, int) and limit > 0 and used >= limit
+
+
+def learned_day_limits(now=None):
+    """{model name tail: requests a day} the providers' own 429s named, from `plan_limits` (believed rows only).
+
+    A limit of 0 means "not on this plan" - the planner never places such a model, so there is nothing to pause. Without the
+    module or the file: {} (nothing learned, nothing paused).
+    """
+    import time as _time
+    try:
+        import plan_limits
+        store = plan_limits.load()
+    except Exception:                                              # noqa: BLE001
+        return {}
+    now = _time.time() if now is None else now
+    out = {}
+    for row in (store.get("models") or {}).values():
+        limit = ((row.get("limits") or {}).get("requests") or {}).get("day")
+        if not isinstance(limit, int) or limit <= 0 or now - float(row.get("at") or 0) >= plan_limits.RECHECK:
+            continue
+        tail = str(row.get("model") or "").rsplit("/", 1)[-1]
+        out[tail] = max(limit, out.get(tail, 0))
+    return out
+
+
+def owner_cap_pauses(policy_text, today, dry_run=False):
+    """Park a paid basket whose owner-set daily cap is reached. Returns (text, notes). Nothing else pauses a basket here."""
     import yaml
     notes, changed = [], policy_text
     parsed = yaml.safe_load(changed) or {}
-    capacity = parsed.get("capacity") or {}
-    if not capacity:
+    if not parsed.get("paid_daily_cap"):
         return changed, notes
 
     prefixes = {}
@@ -774,20 +821,18 @@ def provider_budgets(policy_text, today, dry_run=False):
 
     paused = set((parsed.get("paused") or {}).keys())
     for basket, (used, ok) in sorted(attempts.items()):
-        cap = capacity.get(basket)
-        if not cap or used < int(cap) or basket in paused:
+        reason = owner_cap_reason(basket, used, ok, parsed)
+        if not reason or basket in paused:
             continue
         if dry_run:
-            notes.append("%s: would be paused for today - %d attempts against a documented %s a day"
-                         % (basket, used, cap))
+            notes.append("%s: would be paused for today - %s" % (basket, reason))
             continue
         entry = ("  %s:\n"
-                 "    # auto: the shared daily allowance of this provider is spent (%d attempts, %d\n"
-                 "    # answered, documented %s a day). Nothing is probed until it resets: a spent window\n"
-                 "    # is a fact about a clock.\n"
+                 "    # auto: %s.\n"
+                 "    # Nothing is probed until it resets: a window the owner capped is a fact about a clock.\n"
                  "    retry_after: %s\n"
-                 "    reason: the day's allowance is spent (%d attempts, %d answered)\n"
-                 % (basket, used, ok, cap, tomorrow(today).isoformat(), used, ok))
+                 "    reason: %s\n"
+                 % (basket, reason, tomorrow(today).isoformat(), reason))
         # `paused: null` and `paused: {}` are what an earlier `yaml.safe_dump` leaves behind, and neither
         # matches a plain `paused:` line. Normalise first; never append a second section, because YAML keeps
         # the last of two duplicate keys and the policy would quietly lose the other half.
@@ -797,8 +842,7 @@ def provider_budgets(policy_text, today, dry_run=False):
                 break
         else:
             changed = changed.rstrip() + "\npaused:\n" + entry
-        notes.append("paused `%s` until %s: %d attempts today against a documented %s a day"
-                     % (basket, tomorrow(today).isoformat(), used, cap))
+        notes.append("paused `%s` until %s: %s" % (basket, tomorrow(today).isoformat(), reason))
     return changed, notes
 
 
@@ -1780,21 +1824,9 @@ def token_caps(policy_text):
     return out
 
 
-def models_of(provider):
-    """Every catalogue id belonging to a provider, so a spent token allowance parks all of them."""
-    try:
-        catalog = json.load(io.open(CATALOG, encoding="utf-8"))
-    except Exception:                                             # noqa: BLE001
-        return []
-    items = (catalog.get("models") or {}).get(provider) or []
-    return [str(item.get("id")) for item in items if isinstance(item, dict) and item.get("id")]
-
-
 def main():
     parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
     parser.add_argument("--dry-run", action="store_true", help="only show, change nothing")
-    parser.add_argument("--share", type=float, default=1.0,
-                        help="which share of the daily allowance counts as exhausted (0.9 = stop at 90%%)")
     parser.add_argument("--recheck", action="store_true",
                         help="also re-check structural and capability bans whose `recheck_after` has come,"
                              " and lift a structural one that has earned it - provisionally, as a"
@@ -1890,10 +1922,9 @@ def main():
     changed += lift_notes
     # The provider knows more about its quotas than our journal: one cheap probe of each tier's primary.
     policy_text, probe_notes = probe_primaries(policy_text, today, dry_run=args.dry_run)
-    # Evidence before guesses: a model with no documented ceiling can still be visibly out of its
-    # window, and a provider's shared allowance is invisible to any per-model rule.
+    # Only what a provider said, or what the owner capped on a paid band, pauses anything: a declared `capacity:` never does.
     policy_text, storm_notes = refusal_storms(policy_text, today, dry_run=args.dry_run)
-    policy_text, budget_notes = provider_budgets(policy_text, today, dry_run=args.dry_run)
+    policy_text, budget_notes = owner_cap_pauses(policy_text, today, dry_run=args.dry_run)
     probe_notes = list(probe_notes) + storm_notes + budget_notes
     for note in probe_notes:
         print(note)
@@ -1930,37 +1961,20 @@ def main():
         if extra:
             used_tokens[provider] = used_tokens.get(provider, 0) + extra
     for provider, cap in sorted(token_caps(policy_text).items()):
-        used = used_tokens.get(provider, 0)
-        if not cap:
-            continue
-        share = used / float(cap)
-        print("   tokens today %-16s %s of %s (%.0f%%)" % (provider, used, cap, share * 100))
-        if used < cap * args.share:
-            continue
-        blocked_already = set(current_blocks(policy_text))
-        parked = 0
-        for model in models_of(provider):
-            key = model.split("/")[-1]
-            if already_parked(key, blocked_already):
-                continue
-            policy_text = add_block(policy_text, key, used, cap, today)
-            parked += 1
-        if parked:
-            changed.append("%s is out of tokens for today (%s of %s): %d models parked"
-                           % (provider, used, cap, parked))
-            print("   %s: the day's token allowance is spent - %d models parked until it resets"
-                  % (provider, parked))
+        if cap:
+            used = used_tokens.get(provider, 0)
+            print("   tokens today %-16s %s of %s declared (%.0f%%) - informational: a provider that is out says so (402, 429)"
+                  % (provider, used, cap, used * 100.0 / cap))
 
     blocked_now = set(current_blocks(policy_text))
+    said = learned_day_limits()
     for model, used in sorted(counts.items(), key=lambda kv: -kv[1]):
         if model.startswith("--") or already_parked(model, blocked_now):
             continue
-        pattern, cap = allowance(model, policy_text)
-        if not cap:
-            continue
-        if used >= cap * args.share:
+        cap = said.get(model.rsplit("/", 1)[-1])
+        if day_limit_reached(used, cap):
             policy_text = add_block(policy_text, model, used, cap, today)
-            changed.append("removed %s: %d of %d in a day (rule \"%s\")" % (model, used, cap, pattern))
+            changed.append("removed %s: %d of %d in a day (the limit its provider's own 429 named)" % (model, used, cap))
 
     if not changed:
         busiest = sorted(counts.items(), key=lambda kv: -kv[1])[:3]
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
    """The planner's own lock, held until this process ends: a model-plan run in progress must not have its file replaced under it.
    Exits with nothing written after LOCK_WAIT."""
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


def drop_guessed_pauses(text):
    """(new text, [names]): the `paused:` entries whose reason is the sentence the old guess-based rule wrote. Line by line, so every
    other byte of the file stays as it is."""
    lines = text.split("\n")
    out, dropped, inside, i = [], [], False, 0
    while i < len(lines):
        line = lines[i]
        if line.startswith("paused:"):
            inside = True
        elif inside and line.strip() and not line.startswith(" "):
            inside = False
        found = ENTRY.match(line) if inside else None
        if found:
            j = i + 1
            while j < len(lines) and lines[j].startswith("    "):
                j += 1
            if any(GUESSED.match(row) for row in lines[i:j]):
                dropped.append(found.group(1))
                i = j
                continue
        out.append(line)
        i += 1
    return "\n".join(out), dropped


def write_policy(real, text):
    """The policy in one step, after keeping the FIRST backup; it must still be YAML whose `paused` is a mapping or empty."""
    import yaml
    parsed = yaml.safe_load(text) or {}
    if not isinstance(parsed, dict) or not (parsed.get("paused") is None or isinstance(parsed.get("paused"), dict)):
        sys.exit("%s: the edited policy is not what it was (nothing written)" % real)
    write(real, text)


def rollback(root, apply):
    for _repo, (live, _before, _after) in sorted(FILES.items()):
        real = root + live
        backup = real + ".bak-" + SLUG
        what = "restore the backup" if os.path.exists(backup) else "no backup: nothing to undo"
        print("%s: %s" % (real, what if apply else "would " + what))
        if apply and os.path.exists(backup):
            shutil.copy2(backup, real)
    print(ROLLBACK_STEPS if apply else "\n(nothing was changed: add --apply)")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default="")
    ap.add_argument("--apply", action="store_true", help="write (without it: only say what would happen)")
    ap.add_argument("--rollback", action="store_true", help="undo this install (with --apply)")
    args = ap.parse_args()
    root = args.root
    lock = hold_the_plan_lock(root) if args.apply else None       # noqa: F841 - held until this process ends
    if args.rollback:
        return rollback(root, args.apply)
    hunks = split_diff(DIFF)
    plan, drift = [], []
    for repo, (live, before, after) in sorted(FILES.items()):
        real = root + live
        if not os.path.exists(real):
            drift.append("%s does not exist - this is not the host this change was written for" % real)
            continue
        text = read(real)
        have = md5_text(text)
        if have == after:
            print("%s: already installed (md5 %s)" % (real, have))
        elif have != before:
            drift.append("%s: md5 %s is neither origin/main at %s (%s) nor the installed file (%s)" % (real, have, BASE, before, after))
        else:
            new = patch_text(text, hunks[repo], real)
            if md5_text(new) != after:
                drift.append("%s: the patch gives md5 %s, not the repo's %s" % (real, md5_text(new), after))
            else:
                ast.parse(new)
                plan.append((real, new))
                print("%s: md5 %s = origin/main at %s" % (real, have, BASE))
    if drift:
        for line in drift:
            print("DRIFT " + line)
        print("nothing written: a drifted file belongs to someone else's unfinished change")
        return 1
    policy_real = root + POLICY
    policy_new, dropped = None, []
    if os.path.exists(policy_real):
        policy_new, dropped = drop_guessed_pauses(read(policy_real))
    if not plan and not dropped:
        print("already installed: every file has the repo's md5 and no guessed pause is left in %s, nothing to do" % POLICY)
        return 0
    for name in dropped:
        print("%s: %s - paused by the old rule's guess (a declared capacity): %s"
              % (policy_real, name, "dropped" if args.apply else "would be dropped"))
    for real, new in plan:
        if not args.apply:
            print("%s: would be patched" % real)
        else:
            write(real, new)
            print("%s: patched (first backup %s.bak-%s)" % (real, real, SLUG))
    if args.apply and dropped:
        write_policy(policy_real, policy_new)
        print("%s: %d guessed pause(s) dropped (first backup %s.bak-%s)" % (policy_real, len(dropped), policy_real, SLUG))
    print(STEPS if args.apply else "\n(nothing was written: add --apply)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
