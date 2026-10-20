#!/usr/bin/env python3
"""Demonstrate the deny lifetime against real LiteLLM_SpendLogs evidence. Changes nothing.

The proof behind `rig/.a-deny-that-never-expires-is-a-rig-that-forgets.py`. Run it **on the gateway**,
where the database, the policy and the provider registry live:

    scp rig/.deny-lifetime-demo.py root@192.168.1.162:/tmp/deny-lifetime-demo.py
    scp devtools-stacks/litellm/model-daily-cap root@192.168.1.162:/tmp/model-daily-cap.new
    ssh root@192.168.1.162 'set -a; . /etc/litellm/.env; set +a; python3 /tmp/deny-lifetime-demo.py'

It loads the *candidate* tool from `/tmp/model-daily-cap.new` (point that at `/usr/local/bin/model-daily-cap`
to test what is installed instead), reads the live policy into memory, and exercises every branch: a lift
on real traffic, a `recheck_after: never` refusing to lift on the same evidence, a not-yet-due entry, an
entry with no lifetime, a `capability` entry, a `policy` entry, an unclassified entry, a probe streak
(with `probe_route` stubbed, so no request is spent), a broken streak, a relapse restoring a ban from
real failing traffic, idempotence, and that every pre-existing deny and `agent_unfit` entry survives
byte-identical. Exit code 0 only if all of that holds.
"""
import datetime
import importlib.machinery
import importlib.util
import io
import sys

import yaml

spec = importlib.util.spec_from_loader(
    "mdc", importlib.machinery.SourceFileLoader("mdc", "/tmp/model-daily-cap.new"))
mdc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mdc)

TODAY = datetime.datetime.now(datetime.timezone.utc).date()
LIVE = io.open("/etc/litellm/providers.yaml", encoding="utf-8").read()


def banner(text):
    print("\n" + "=" * 96)
    print(text)
    print("=" * 96)


# ---------------------------------------------------------------------------------------------
banner("0. Every live deny entry: is it due, is it permanent, and what does the log say?")
texts = mdc.deny_entry_texts(LIVE)
for name in sorted(texts):
    body = texts[name]
    kind = mdc.deny_kind(body) or "(none)"
    perm = mdc.permanent_deny(body)
    when = mdc.RECHECK_SHAPE.search(body)
    when = when.group(1) if when else ("never" if mdc.RECHECK_NEVER_SHAPE.search(body) else "-")
    scope = mdc.deny_providers(body)
    ev = mdc.scope_evidence(name, scope, mdc.LIFT_WINDOW_DAYS)
    good, why = mdc.lift_verdict(ev, TODAY)
    print("  %-38s kind=%-11s recheck_after=%-11s permanent=%-5s liftable=%s"
          % (name[:38], kind, when, perm, kind in mdc.LIFT_KINDS and not perm))
    print("      scope=%-14s ok=%-5d bad=%-5d ok_days=%s" %
          (",".join(scope) or "(any)", ev["ok"], ev["bad"], ",".join(ev["ok_days"]) or "-"))
    print("      verdict: %s %s" % ("LIFT" if good else "keep", why))


# ---------------------------------------------------------------------------------------------
banner("1. Find a route whose real traffic clears the bar, to build a genuinely expired deny on")
rows = mdc.psql_rows(
    "select model, coalesce(api_base,''), count(*), count(*) filter (where status='success') "
    "from \"LiteLLM_SpendLogs\" "
    "where coalesce(metadata->>'user_api_key_alias','') <> 'litellm-internal-health-check' "
    "  and \"startTime\" >= (now() at time zone 'UTC') - interval '7 days' group by 1,2;") or []
baskets = mdc.registry_baskets()
seen = {}
for row in rows:
    if len(row) < 4:
        continue
    bare = row[0].split("/")[-1]
    basket = mdc.row_basket(row[0], row[1], baskets)
    key = (bare, basket)
    calls, ok = seen.get(key, (0, 0))
    seen[key] = (calls + int(row[2]), ok + int(row[3]))

winner = None
for (bare, basket), (calls, ok) in sorted(seen.items(), key=lambda kv: -kv[1][1]):
    if not basket or not mdc.SAFE_PATTERN.match(bare) or len(bare) < 12:
        continue
    ev = mdc.scope_evidence(bare, [basket], mdc.LIFT_WINDOW_DAYS)
    good, why = mdc.lift_verdict(ev, TODAY)
    if good:
        print("  PASSES the bar: %-38s on %-16s %s" % (bare, basket, why))
        winner = winner or (bare, basket, why)
if not winner:
    print("  nothing in the last 7 days clears the bar - the demonstration cannot be honest; stopping")
    sys.exit(2)
MODEL, BASKET, WHY = winner
print("\n  using %s on %s" % (MODEL, BASKET))


def with_deny(extra_fields, name=None):
    """The live policy plus one constructed deny entry, expired yesterday."""
    name = name or MODEL
    entry = ("  %s:\n"
             "    # constructed by the demonstration - evidence is real, the entry is not\n"
             "    reason: \"a constructed structural ban for the demonstration\"\n"
             "    providers:\n    - %s\n%s" % (name, BASKET, extra_fields))
    return LIVE.replace("\ndeny:\n", "\ndeny:\n" + entry, 1)


YESTERDAY = (TODAY - datetime.timedelta(days=1)).isoformat()

CASES = [
    ("structural, recheck_after expired yesterday  -> MUST LIFT",
     "    kind: 'structural'\n    recheck_after: '%s'\n" % YESTERDAY, True),
    ("structural, recheck_after: never             -> MUST NOT LIFT",
     "    kind: 'structural'\n    recheck_after: never\n", False),
    ("structural, recheck_after in the future      -> MUST NOT LIFT (not due yet)",
     "    kind: 'structural'\n    recheck_after: '%s'\n"
     % (TODAY + datetime.timedelta(days=9)).isoformat(), False),
    ("structural, no recheck_after at all          -> MUST NOT LIFT (no lifetime given)",
     "    kind: 'structural'\n", False),
    ("capability, recheck_after expired yesterday  -> MUST NOT LIFT (needs a tool-call bench)",
     "    kind: 'capability'\n    recheck_after: '%s'\n" % YESTERDAY, False),
    ("policy, recheck_after expired yesterday      -> MUST NOT LIFT (the owner's decision)",
     "    kind: 'policy'\n    recheck_after: '%s'\n" % YESTERDAY, False),
    ("no kind at all, recheck_after expired        -> MUST NOT LIFT (unclassified)",
     "    recheck_after: '%s'\n" % YESTERDAY, False),
]

banner("2. The same evidence against seven differently-marked denies")
failures = []
lifted_policy = None
for title, fields, expect_lift in CASES:
    text = with_deny(fields)
    out, notes = mdc.recheck_denies(text, TODAY, dry_run=False, limit=0)
    parsed = yaml.safe_load(out) or {}
    gone = MODEL not in (parsed.get("deny") or {})
    unfit = MODEL in (parsed.get("agent_unfit") or {})
    record = (parsed.get("deny_lifted") or {}).get(MODEL)
    ok = (gone and unfit and record) if expect_lift else (not gone and not record)
    print("\n  %-60s %s" % (title, "PASS" if ok else "*** FAIL ***"))
    print("      deny removed=%-5s agent_unfit=%-5s deny_lifted record=%s" % (gone, unfit, bool(record)))
    for note in notes:
        if MODEL in note:
            print("      | " + note[:150])
    if not ok:
        failures.append(title)
    if expect_lift and ok:
        lifted_policy = out
        print("      --- the record written into deny_lifted ---")
        for key, value in sorted(record.items()):
            print("          %-18s %s" % (key, str(value)[:110]))
        print("      --- the agent_unfit note ---")
        print("          %s" % str((parsed.get("agent_unfit") or {})[MODEL])[:170])

# ---------------------------------------------------------------------------------------------
banner("2b. The other door: a probe streak. `probe_route` is STUBBED here - no request is spent -\n"
       "    because what is under test is the streak rule, not whether a provider answers tonight.")

SILENT = "dots-3-note-preview"          # a live structural deny with no traffic at all in the log
real_probe, real_scoped = mdc.probe_route, mdc.scoped_route_for
mdc.scoped_route_for = lambda model, providers: "stub:%s" % model


def run_day(text, day, answer):
    mdc.probe_route = lambda route: (answer, "" if answer else "HTTP 404 Not Found")
    text = mdc.set_entry_field(text, SILENT, "recheck_after", day.isoformat())
    out, notes = mdc.recheck_denies(text, day, dry_run=False, limit=3)
    body = mdc.deny_entry_texts(out).get(SILENT, "")
    parsed = yaml.safe_load(out) or {}
    print("  day %s probe=%-5s -> streak %-34s deny still there=%s"
          % (day, answer, mdc.probe_ok_days(body) or "[]", SILENT in (parsed.get("deny") or {})))
    for note in notes:
        if SILENT in note:
            print("      | " + note[:165])
    return out


print("\n  three answers on three separate days:")
text = LIVE
for back in (2, 1, 0):
    text = run_day(text, TODAY - datetime.timedelta(days=back), True)
parsed = yaml.safe_load(text) or {}
streak_lift = (SILENT not in (parsed.get("deny") or {})
               and SILENT in (parsed.get("agent_unfit") or {})
               and SILENT in (parsed.get("deny_lifted") or {}))
print("  => lifted on the third day: %s %s" % (streak_lift, "PASS" if streak_lift else "*** FAIL ***"))
if not streak_lift:
    failures.append("probe streak did not lift on the third day")

print("\n  two answers, then a refusal, then an answer - the streak must not carry over:")
text = LIVE
for back, answer in ((3, True), (2, True), (1, False), (0, True)):
    text = run_day(text, TODAY - datetime.timedelta(days=back), answer)
parsed = yaml.safe_load(text) or {}
held = SILENT in (parsed.get("deny") or {})
print("  => still denied after the reset: %s %s" % (held, "PASS" if held else "*** FAIL ***"))
if not held:
    failures.append("a reset streak still lifted")
mdc.probe_route, mdc.scoped_route_for = real_probe, real_scoped

# ---------------------------------------------------------------------------------------------
banner("3. The lifted model relapses: real failing traffic must put the ban straight back")
if lifted_policy is None:
    print("  nothing was lifted, so nothing can relapse")
    failures.append("no lift to relapse")
else:
    bad = None
    for (bare, basket), (calls, ok) in sorted(seen.items(), key=lambda kv: -kv[1][0]):
        if not basket or not mdc.SAFE_PATTERN.match(bare):
            continue
        ev = mdc.scope_evidence(bare, [basket], 7)
        total = ev["ok"] + ev["bad"]
        if total >= mdc.RELAPSE_MIN_CALLS and ev["ok"] / float(total) < mdc.RELAPSE_MIN_OK_RATE:
            bad = (bare, basket, ev["ok"], total)
            break
    if not bad:
        print("  no route in the log is currently failing enough to demonstrate a relapse")
        failures.append("no relapse candidate")
    else:
        print("  a genuinely failing route: %s on %s, %d of %d succeeded in 7 days" % bad)
        # The record under test is the one just written, re-pointed at the failing route, and the
        # relapse window widened to the 7 days that route's failures actually sit in. Same code path.
        text = lifted_policy.replace("\n  %s:\n    lifted_on" % MODEL, "\n  %s:\n    lifted_on" % bad[0])
        text = mdc.write_lifted(text, bad[0], dict(
            (yaml.safe_load(lifted_policy) or {})["deny_lifted"][MODEL], providers=[bad[1]]))
        text = mdc.add_agent_unfit(text, bad[0], "provisional, for the relapse demonstration",
                                   TODAY.isoformat())
        was_window = mdc.RELAPSE_WINDOW_DAYS
        mdc.RELAPSE_WINDOW_DAYS = 7
        out, notes = mdc.check_relapse(text, TODAY, dry_run=False)
        mdc.RELAPSE_WINDOW_DAYS = was_window
        parsed = yaml.safe_load(out) or {}
        back = bad[0] in (parsed.get("deny") or {})
        unfit_gone = bad[0] not in (parsed.get("agent_unfit") or {})
        print("  deny restored=%-5s agent_unfit removed=%-5s" % (back, unfit_gone))
        for note in notes:
            print("      | " + note[:190])
        if back:
            entry = mdc.deny_entry_texts(out)[bad[0]]
            print("  --- the restored entry ---")
            for line in entry.splitlines():
                print("      " + line)
        if not (back and unfit_gone):
            failures.append("relapse did not restore the ban")

# ---------------------------------------------------------------------------------------------
banner("4. Idempotence: running the lift twice changes nothing the second time")
if lifted_policy is not None:
    again, notes = mdc.recheck_denies(lifted_policy, TODAY, dry_run=False, limit=0)
    print("  second run identical: %s" % (again == lifted_policy))
    if again != lifted_policy:
        failures.append("not idempotent")
    p1 = yaml.safe_load(lifted_policy) or {}
    p2 = yaml.safe_load(LIVE) or {}
    kept = [k for k in p2 if k in p1]
    print("  top-level keys preserved: %d of %d (added: %s)"
          % (len(kept), len(p2), sorted(set(p1) - set(p2))))
    if len(kept) != len(p2):
        failures.append("a top-level key was lost")
    # The neighbours matter as much as the entry: `drop_mapping_entry` and `add_agent_unfit` both splice
    # by line into sections three other tools also write.
    was_unfit = set(p2.get("agent_unfit") or {})
    now_unfit = set(p1.get("agent_unfit") or {})
    print("  agent_unfit: %d before, %d after, pre-existing all intact: %s"
          % (len(was_unfit), len(now_unfit), was_unfit <= now_unfit))
    if not was_unfit <= now_unfit:
        failures.append("an existing agent_unfit entry was lost: %s" % sorted(was_unfit - now_unfit))
    was_deny = set(p2.get("deny") or {})
    now_deny = set(p1.get("deny") or {})
    print("  deny: %d before, %d after; only the lifted one left: %s"
          % (len(was_deny), len(now_deny), sorted(was_deny - now_deny) == [] and MODEL not in now_deny))
    if was_deny - now_deny:
        failures.append("a live deny entry was lost: %s" % sorted(was_deny - now_deny))
    for name in sorted(was_unfit):
        if str(p1["agent_unfit"][name]) != str(p2["agent_unfit"][name]):
            failures.append("agent_unfit `%s` was rewritten" % name)
    for name in sorted(was_deny):
        if yaml.safe_dump(p1["deny"][name]) != yaml.safe_dump(p2["deny"][name]):
            failures.append("deny `%s` was rewritten" % name)
    print("  every pre-existing deny and agent_unfit value byte-identical: %s"
          % (not [f for f in failures if "rewritten" in f]))

banner("RESULT: %s" % ("ALL CHECKS PASSED" if not failures else "FAILURES: " + "; ".join(failures)))
sys.exit(1 if failures else 0)
