# -*- coding: utf-8 -*-
"""`rig-model-46`: the reliability figure stops being a provider-wide seven-day flat mean.

Measured on the live gateway (LXC 104) on 2026-09-13, re-run before this was written:

    reliability.json      openrouter {calls: 10033, ok_rate: 0.407}
    spend log, by day     09-05 98.7  09-06 93.3  09-07 40.8  09-08 18.3
                          09-09 97.9  09-10 92.0  09-11 100  09-12 97.1  09-13 100

Five healthy days behind a two-day incident, and the incident was one model rather than one
provider: `nemotron-3-ultra-550b` failed 364 (09-07) + 3262 (09-08) at openrouter and 49 + 77 at
nvidia_nim in the same hours. `model-plan` read that 0.407 per *provider* and weighted it 0.4-0.6,
so every unrelated deployment openrouter sells was ranked as if it had failed too - and went on being
ranked that way after the rig had already demoted the offender (openrouter traffic fell from ~1000
calls/day to 55-81/day on 09-11 and stayed there; the score did not follow).

Three changes, and the second is the one that actually did the work.

**A day is one observation, not `calls` of them.** This is the part the task file does not name and
the data insists on. A failing route retries, so failures manufacture their own weight: openrouter
took 5,321 calls on 09-08 at 18% and 55-81 a day once it was healthy. Decaying the *calls* barely
moved it - measured at a two-day half-life, 0.407 -> 0.494, still an outage. Decaying *days* gives
0.902. The same change moves other providers the other way, which is the evidence that it is not a
thumb on openrouter's scale:

    provider      flat 7d   per-day, half-life 2d
    openrouter      0.395          0.902     incident over, five clean days
    nvidia_nim      0.853          0.936     recovered
    openai          0.930          0.833     a bad 09-10 (45/159) that 09-07's 1,889 clean calls hid
    ollama          0.944          0.696     broke on 09-11 and 09-12, on days too quiet to outvote

`ollama` is the case that matters for the task file's warning about intermittent failure: its two
broken days carried 8 and 11 calls against 253 clean ones on 09-07, so a call-weighted mean buried
them. Per-day weighting is what makes an intermittent provider *more* visible, not less, and it is
why this does not need a shorter window to work.

**Recency by decay, not by a shorter boundary.** The window says which evidence is admissible; the
half-life says how fast it stops being about now. A shorter window only moves the cliff - the next
two-day outage lands one day inside it instead of five and the identical failure repeats. At a
two-day half-life yesterday keeps 71% of its weight, five days back 18%, seven 8%: the incident never
vanishes, it stops deciding. The window's own edge is then harmless, because a day reaching it is
already worth 8%.

**Attribution per deployment, with the provider as the prior and not the verdict.** The spend log
carries the routed name, so a deployment's own record is available wherever it has one; the provider's
record is what an unknown route inherits. Rather than switching at a threshold, the deployment's rate
is shrunk toward its provider's by how little is known about the route itself, so nothing jumps as a
route crosses a line.

The third direction the task file offers - discounting failures the rig has already acted on - is
deliberately **not** taken, and the reason is the interesting part. That double-punishment only ever
existed because the figure was pooled: once each deployment is scored on its own record, a denied
route's failures count against that route and against nothing else, which is not punishment twice but
attribution once. Excluding them from the provider's prior would be the laundering the task file warns
about, so nothing is excluded - openrouter's prior still contains every one of nemotron's 3,203
failures, merely faded by five days. There is nothing to launder because nothing was removed.

Two smaller corrections fall out of reading the log rather than trusting its columns:

* Only rows carrying a `model_id` are counted. The spend log holds two shapes - router rows, which
  name a real deployment and can fail, and alias-level rows with no `model_id`, which are either an
  alias that never reached a deployment (all failures: `reasoning-fb1` 812/812) or a bare model name
  (all successes: `codestral-2508` 1294/1294). Mixing the two biased every provider; measured, groq
  reads 0.989 flat and 0.864 on deployment rows alone.
* The provider is taken from the routed prefix, not from `custom_llm_provider`. That column is wrong
  on failures: 423 rows naming the `nvidia_nim/nvidia/nemotron-3-ultra-550b-a55b` deployment are
  filed under `openrouter`, every one of them a failure.

And the part that outlives the arithmetic: the figure now carries its own window and freshness.
`model-reliability` writes each provider's day-by-day sequence beside the flat mean, so the query the
reader of `rig-model-46` had to run by hand before catching the error is already in the file;
`model-plan --check` prints the measured rate with `d` or `p` for where it came from and a header line
saying what it averages over; and the days are weighted at *read* time, so a collector that stops
running makes the number go quiet instead of freezing. `rig-overseer-29` and `rig-model-36` are the
same defect wearing other clothes - a stored aggregate presented as a current fact.

Installs onto `model-plan` and `model-reliability`. Idempotent: a file already carrying
`RELIABILITY_HALF_LIFE_DAYS` (or the collector's `_daily`) is left alone.
"""
import argparse
import ast
import os
import subprocess
import sys
import tempfile

PLAN_GUARD = "RELIABILITY_HALF_LIFE_DAYS"
COLLECTOR_GUARD = "rig-model-46"          # the marker the appended block carries, so a re-run is a no-op


PLAN_CONST_OLD = '''RELIABILITY = "/etc/litellm/reliability.json"
TOKENS = "/etc/litellm/tokens.json"
_JSON_CACHE = {}'''

PLAN_CONST_NEW = '''RELIABILITY = "/etc/litellm/reliability.json"
TOKENS = "/etc/litellm/tokens.json"

# rig-model-46 - what the reliability figure is an average of, stated once, here.
#
# It used to be a flat seven-day success rate per provider, inherited by every deployment that
# provider sells. Measured 2026-09-13: openrouter read 0.407 while its last five days ran 97.9, 92.0,
# 100, 97.1, 100 - the mean was almost entirely one two-day incident in nemotron-3-ultra-550b, a model
# that failed on nvidia_nim in the same hours, so it was never an openrouter property at all.
#
# A day is one observation, not `calls` of them. A failing route retries, so failures manufacture
# their own weight: openrouter took 5,321 calls on 09-08 at 18% against 55-81 a day once it was
# healthy, and decaying the calls still left the incident in charge (0.494 at this half-life).
# Weighting days instead reads 0.902 - and moves ollama the other way, 0.944 -> 0.696, because its
# two broken days were quiet ones a call-weighted mean had buried. That is the point: an intermittent
# provider becomes more visible here, not less, which is why this needs no shorter window.
#
# The window says which evidence is admissible; the half-life says how fast it stops being about now.
# Shortening the window only moves the cliff to where the next outage will land. At a two-day
# half-life yesterday keeps 71%, five days back 18%, seven 8% - so the window's own edge is harmless.
RELIABILITY_WINDOW_DAYS = 7
RELIABILITY_HALF_LIFE_DAYS = 2.0
RELIABILITY_VOLUME_FLOOR = 20.0     # calls below which a day speaks proportionally more quietly
RELIABILITY_PRIOR_WEIGHT = 0.5      # how much provider to mix into a route we barely know
RELIABILITY_MIN_EVIDENCE = 0.5      # below this the figure is the provider's, and says so

_JSON_CACHE = {}'''


PLAN_FUNC_OLD = '''def reliability_of(provider):
    """Share of calls that succeeded, or None when we have too few to say anything."""
    data = load_json_cached(RELIABILITY)
    row = data.get(PROVIDER_ALIAS.get(provider, provider)) or {}
    calls = row.get("calls") or 0
    if calls < 5:
        return None
    return float(row.get("ok_rate") or 0)'''

PLAN_FUNC_NEW = '''def _reliability_daily():
    """The per-day buckets `model-reliability` writes, or {} for a file written before rig-model-46."""
    daily = (load_json_cached(RELIABILITY) or {}).get("_daily")
    return daily if isinstance(daily, dict) else {}


def _reliability_days(buckets, names):
    """Every day either spelling of this key was logged under, summed.

    Two spellings, never two routes: `prefix/id` and `provider/id` are what one deployment is written
    as when the basket name and the LiteLLM prefix differ (`ollama` and `ollama_chat`). The bare
    catalogue id is deliberately not among them - `nemotron-3-ultra-550b-a55b` exists at two providers
    and merging those is the confusion this whole change is here to undo.
    """
    merged = {}
    seen = set()
    for name in names:
        if not name or name in seen:
            continue
        seen.add(name)
        rows = buckets.get(name) if isinstance(buckets, dict) else None
        if not isinstance(rows, dict):
            continue
        for day, pair in rows.items():
            try:
                calls, ok = int(pair[0]), int(pair[1])
            except (TypeError, ValueError, IndexError, KeyError):
                continue
            had = merged.get(day) or (0, 0)
            merged[day] = (had[0] + calls, had[1] + ok)
    return merged


def _reliability_rate(days):
    """(rate, evidence): the recency-weighted mean of this key's daily success rates.

    `evidence` is the sum of the weights - roughly "how many recent full days of traffic this is" -
    and it is what decides how far the figure is trusted against the provider's. It also carries the
    freshness for free: a collector that stopped running leaves every day older, every weight smaller,
    and the figure falls below RELIABILITY_MIN_EVIDENCE and goes quiet instead of freezing.
    """
    import datetime as _dt
    today = _dt.datetime.now(_dt.timezone.utc).date()      # `startTime` is naive UTC; so is this
    num = den = 0.0
    for day, (calls, ok) in (days or {}).items():
        if calls <= 0:
            continue
        try:
            parts = [int(p) for p in str(day).split("-")[:3]]
            age = (today - _dt.date(*parts)).days
        except (TypeError, ValueError):
            continue
        if age < 0 or age > RELIABILITY_WINDOW_DAYS:
            continue
        weight = (0.5 ** (age / RELIABILITY_HALF_LIFE_DAYS))
        weight *= min(1.0, calls / RELIABILITY_VOLUME_FLOOR)   # a three-call day is not a full vote
        if weight <= 0:
            continue
        num += weight * (float(ok) / calls)
        den += weight
    return ((num / den) if den else None), den


def reliability_record(item):
    """What we know about this route answering, how sure we are, and how old the knowledge is.

    A dict rather than a number, on purpose. rig-overseer-29 and rig-model-36 are this same defect in
    other clothes - a stored aggregate read as a current fact because nothing beside it said what it
    averaged over - so anything that prints this figure can print its window with it.
    """
    provider = item.get("provider")
    prefix = PROVIDER_ALIAS.get(provider, provider)
    meta = (load_json_cached(RELIABILITY) or {}).get("_meta") or {}
    record = {"value": None, "basis": "none", "evidence": 0.0,
              "window_days": RELIABILITY_WINDOW_DAYS,
              "half_life_days": RELIABILITY_HALF_LIFE_DAYS,
              "as_of": meta.get("as_of") or ""}
    buckets = _reliability_daily()
    if not buckets:
        # A `model-reliability` older than rig-model-46 wrote only the flat per-provider mean. Use it
        # rather than go blind on a routing decision, but mark it: a caller that cannot tell the two
        # apart is exactly how this defect happened in the first place.
        row = (load_json_cached(RELIABILITY) or {}).get(prefix) or {}
        if (row.get("calls") or 0) >= 5:
            record["value"] = float(row.get("ok_rate") or 0)
            record["basis"] = "flat"
        return record
    prior, prior_evidence = _reliability_rate(
        _reliability_days(buckets.get("providers") or {}, (prefix, provider)))
    if prior_evidence < RELIABILITY_MIN_EVIDENCE:
        prior = None
    model = str(item.get("id") or "")
    own, own_evidence = _reliability_rate(_reliability_days(
        buckets.get("deployments") or {},
        ("%s/%s" % (prefix, model), "%s/%s" % (provider, model))))
    if own is None and prior is None:
        return record
    if own is None:
        record.update(value=prior, basis="provider", evidence=prior_evidence)
        return record
    if prior is None:
        if own_evidence < RELIABILITY_MIN_EVIDENCE:
            return record
        record.update(value=own, basis="deployment", evidence=own_evidence)
        return record
    # Shrunk toward the provider by how little we know about the route itself, rather than switched at
    # a threshold: three recent days and the route is judged on them, one quiet day and it is mostly
    # judged as its provider, and nothing jumps as it crosses a line.
    #
    # The provider's prior keeps every failure its deployments ever logged, including the ones the rig
    # has since denied. That is the task's "do not let a provider launder a bad record": nothing is
    # subtracted, so there is nothing to subtract. Counting a denied route's failures against that
    # route and against nothing else is attribution once, not punishment twice.
    record.update(value=((own_evidence * own + RELIABILITY_PRIOR_WEIGHT * prior)
                         / (own_evidence + RELIABILITY_PRIOR_WEIGHT)),
                  evidence=own_evidence,
                  basis=("deployment" if own_evidence >= RELIABILITY_MIN_EVIDENCE else "provider"))
    return record


def reliability_legend():
    """One line saying what every `reliab` figure in a run is an average of."""
    if not _reliability_daily():
        return ("a flat %d-day per-provider mean (marked `!`) - `model-reliability` has not written "
                "per-day buckets yet, so no route is judged on its own record"
                % RELIABILITY_WINDOW_DAYS)
    meta = (load_json_cached(RELIABILITY) or {}).get("_meta") or {}
    return ("per deployment where the route has its own record (`d`), else its provider (`p`); "
            "%d-day window, half-life %.0f days, spend log read to %s"
            % (RELIABILITY_WINDOW_DAYS, RELIABILITY_HALF_LIFE_DAYS,
               meta.get("as_of") or "an unrecorded day"))


def reliability_of(item):
    """Share of this route's recent days that answered, or None when we cannot say.

    Takes the item, not its provider: that signature was the defect (rig-model-46). One deployment's
    two-day outage used to score every other deployment the same provider sells, for five more days,
    and went on doing it after the rig had demoted the offender.
    """
    return reliability_record(item).get("value")'''


PLAN_POOL_OLD = '''        "reliability": reliability_of(item.get("provider")),'''
PLAN_POOL_NEW = '''        "reliability": reliability_of(item),'''


PLAN_HEADER_OLD = '''    print("Catalogue: %d models from the enabled services (%s)" % (len(models), ", ".join(sorted(enabled))))'''
PLAN_HEADER_NEW = '''    print("Catalogue: %d models from the enabled services (%s)" % (len(models), ", ".join(sorted(enabled))))
    # rig-model-46: the `reliab` column below is a rate over a stated window, and says so here, because
    # the same figure without a window produced a wrong recommendation from a human reader in minutes.
    print("Reliability: %s" % reliability_legend())'''


PLAN_PRINT_OLD = '''            cat = m.get("_rating_cat") or "overall"
            item_imputed = m.get("_rating_imputed")
            cost = monthly_cost(m, name)
            money = "free" if not cost else ("$%s/mo" % cost if cost is not None else "  ?  ")
            print("   %s %-36s %-14s score %4.2f | %-8s %s bench %s speed %s limit %s reliab %s %s" % (
                role, m["id"][:36], m["provider"], m.get("_score") or 0,
                cat[:8], pct("rating"), pct("bench"), pct("speed"), pct("capacity"),
                pct("reliability"), money))'''

PLAN_PRINT_NEW = '''            def reliab():
                """The measured rate and where it came from, rather than the pool-normalised rank.

                This column used to print the normalised value - a position within this tier's spread,
                not a rate at all, with nothing saying what it averaged over. `d` is the route's own
                record, `p` its provider's, `!` a pre-rig-model-46 flat mean.
                """
                rec = reliability_record(m)
                if rec.get("value") is None:
                    return "  \\u2014  "
                return "%3d%%%s" % (round(rec["value"] * 100),
                                    {"deployment": "d", "provider": "p", "flat": "!"}.get(
                                        rec.get("basis"), "?"))
            cat = m.get("_rating_cat") or "overall"
            item_imputed = m.get("_rating_imputed")
            cost = monthly_cost(m, name)
            money = "free" if not cost else ("$%s/mo" % cost if cost is not None else "  ?  ")
            print("   %s %-36s %-14s score %4.2f | %-8s %s bench %s speed %s limit %s reliab %s %s" % (
                role, m["id"][:36], m["provider"], m.get("_score") or 0,
                cat[:8], pct("rating"), pct("bench"), pct("speed"), pct("capacity"),
                reliab(), money))'''


COLLECTOR_OLD = r'''for pair in "$OUT_REL" "$OUT_TOK"; do
  if [ -s "$pair.tmp" ] && grep -q '{' "$pair.tmp"; then
    mv "$pair.tmp" "$pair"
    echo "Wrote $pair"
  else
    rm -f "$pair.tmp"
    echo "  [!] $pair not updated (empty result)"
  fi
done'''

COLLECTOR_NEW = r'''for pair in "$OUT_REL" "$OUT_TOK"; do
  if [ -s "$pair.tmp" ] && grep -q '{' "$pair.tmp"; then
    mv "$pair.tmp" "$pair"
    echo "Wrote $pair"
  else
    rm -f "$pair.tmp"
    echo "  [!] $pair not updated (empty result)"
  fi
done

# rig-model-46 — the same file, now saying what its number is an average of.
#
# The flat per-provider mean above is left exactly as it was, for every reader that already knows it.
# Beside it goes the evidence it came from: one row per deployment per day. `model-plan` weights those
# days by age at *read* time, which is the point — a figure decayed at write time freezes silently if
# this script stops running, and an aggregate that cannot tell you it is stale is the whole defect
# (openrouter read 0.407 on 2026-09-13 after five days at 92–100%, because one model's two-day outage
# on 09-07/09-08 was still inside a flat seven-day window).
#
# Two things this query does not take on trust. Only rows with a `model_id` are counted: the log also
# holds alias-level rows that name no deployment, and they are all-or-nothing — an alias that never
# reached one (`reasoning-fb1`, 812 of 812 failed) or a bare model name (`codestral-2508`, 1294 of
# 1294 succeeded). Mixing them biased every provider; groq reads 0.989 that way and 0.864 on
# deployment rows alone. And the provider is the routed prefix rather than `custom_llm_provider`,
# because that column is wrong on failures: 423 rows naming an `nvidia_nim` deployment are filed under
# `openrouter`, every one of them a failure.
#
# `startTime` is naive UTC, as the queries above already note, so this window is `(now() at time zone
# 'UTC')` like the rest. `dt` rather than `day` for the column: `day` is a keyword here and the parser
# refuses it.
psql "$URL" -Atc "
select json_build_object(
  'window_days', $DAYS,
  'providers', coalesce((select json_object_agg(p, d) from (
      select p, json_object_agg(dt, json_build_array(c, o)) d from (
        select split_part(model,'/',1) p, date(\"startTime\")::text dt,
               count(*) c, count(*) filter (where status = 'success') o
        from \"LiteLLM_SpendLogs\"
        where \"startTime\" > (now() at time zone 'UTC') - interval '$DAYS days'
          and coalesce(model_id,'') <> '' and position('/' in model) > 0
        group by 1,2) a group by 1) b), '{}'::json),
  'deployments', coalesce((select json_object_agg(m, d) from (
      select m, json_object_agg(dt, json_build_array(c, o)) d from (
        select model m, date(\"startTime\")::text dt,
               count(*) c, count(*) filter (where status = 'success') o
        from \"LiteLLM_SpendLogs\"
        where \"startTime\" > (now() at time zone 'UTC') - interval '$DAYS days'
          and coalesce(model_id,'') <> '' and position('/' in model) > 0
        group by 1,2) a group by 1) b), '{}'::json)
);" > "$OUT_REL.daily" 2>/dev/null

if [ -s "$OUT_REL.daily" ] && grep -q '"deployments"' "$OUT_REL.daily" && [ -s "$OUT_REL" ]; then
  python3 - "$OUT_REL" "$OUT_REL.daily" <<'PY'
import json
import os
import sys
from datetime import datetime, timezone

rel_path, daily_path = sys.argv[1], sys.argv[2]
with open(rel_path, encoding="utf-8") as handle:
    rel = json.load(handle)
with open(daily_path, encoding="utf-8") as handle:
    daily = json.load(handle)

providers = daily.get("providers") or {}
deployments = daily.get("deployments") or {}
window = int(daily.get("window_days") or 7)
days = sorted({d for rows in providers.values() for d in rows})
as_of = days[-1] if days else ""

# The sequence beside the mean, because reading `ok_rate` as a current condition is the failure being
# fixed and the day-by-day is the query that catches it. It was run by hand, after the fact, once.
for name, rows in providers.items():
    row = rel.get(name)
    if not isinstance(row, dict):
        row = {}
        rel[name] = row
    row["ok_rate_means"] = ("a flat %d-day mean over every logged row: a description of the window, "
                            "not of now. Read by_day before quoting it." % window)
    row["by_day"] = " ".join(
        ("%s %d%%" % (d[5:], round(100.0 * rows[d][1] / rows[d][0])) if rows[d][0] else "%s -" % d[5:])
        for d in sorted(rows))
    row["as_of"] = as_of

out = {"_meta": {
    "written_by": "model-reliability",
    "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    "as_of": as_of,
    "window_days": window,
    "counts": "deployment rows only (model_id present); provider is the routed prefix",
    "read_by": "model-plan weights _daily by age at read time - see reliability_record()",
}}
for name in sorted(k for k in rel if not str(k).startswith("_")):
    out[name] = rel[name]
out["_daily"] = {"providers": providers, "deployments": deployments}

# The mode is carried explicitly: a sibling tool lost an executable bit to exactly this rewrite and
# systemd answered 203/EXEC.
mode = os.stat(rel_path).st_mode & 0o7777
tmp = rel_path + ".tmp-daily"
with open(tmp, "w", encoding="utf-8") as handle:
    json.dump(out, handle, indent=1)
    handle.write("\n")
    handle.flush()
    os.fsync(handle.fileno())
os.chmod(tmp, mode)
os.replace(tmp, rel_path)
print("Wrote %s with day-by-day for %d provider(s) and %d deployment(s), read to %s"
      % (rel_path, len(providers), len(deployments), as_of or "no day at all"))
PY
  rm -f "$OUT_REL.daily"
else
  rm -f "$OUT_REL.daily"
  echo "  [!] per-day buckets not written - model-plan will fall back to the flat mean and say so"
fi'''


def read(path):
    with open(path, encoding="utf-8", newline="") as handle:
        return handle.read()


def check_python(text):
    ast.parse(text)


def check_bash(text):
    handle = tempfile.NamedTemporaryFile("w", suffix=".sh", delete=False, encoding="utf-8",
                                         newline="\n")
    try:
        handle.write(text)
        handle.close()
        done = subprocess.run(["bash", "-n", handle.name], capture_output=True, text=True,
                              check=False)
        if done.returncode != 0:
            raise SystemExit("  [!!] bash -n refused the result:\n%s" % done.stderr.strip())
    finally:
        os.unlink(handle.name)


def patch(path, guard, edits, validate, slug):
    if not os.path.isfile(path):
        print("  [!!] %s: not here" % path)
        return 0
    text = read(path)
    if guard in text:
        print("  %s: already carries rig-model-46 - skipped" % os.path.basename(path))
        return 0
    for old, new in edits:
        if old not in text:
            raise SystemExit("  [!!] %s: anchor not found, refusing to guess:\n%s"
                             % (path, old.strip().splitlines()[0]))
        if text.count(old) != 1:
            raise SystemExit("  [!!] %s: anchor appears %d times, refusing to guess:\n%s"
                             % (path, text.count(old), old.strip().splitlines()[0]))
        text = text.replace(old, new, 1)
    validate(text)
    with open(path + slug, "w", encoding="utf-8", newline="") as backup:
        backup.write(read(path))
    # The mode is read before the write and restored before the rename. A sibling tool lost its
    # executable bit to this exact sequence tonight and systemd refused it with 203/EXEC.
    mode = os.stat(path).st_mode & 0o7777
    tmp = path + ".tmp-rm46"
    with open(tmp, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
        handle.flush()
        os.fsync(handle.fileno())
    os.chmod(tmp, mode)
    os.replace(tmp, path)
    print("  %s: reliability is per deployment and recency-weighted (mode %o kept, backup at %s)"
          % (os.path.basename(path), mode, os.path.basename(path) + slug))
    return 1


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--model-plan", action="append", default=[])
    parser.add_argument("--model-reliability", action="append", default=[])
    args = parser.parse_args()
    slug = ".bak-reliability-by-deployment-and-recency"
    changed = 0
    for path in args.model_plan:
        changed += patch(path, PLAN_GUARD,
                         [(PLAN_CONST_OLD, PLAN_CONST_NEW),
                          (PLAN_FUNC_OLD, PLAN_FUNC_NEW),
                          (PLAN_POOL_OLD, PLAN_POOL_NEW),
                          (PLAN_HEADER_OLD, PLAN_HEADER_NEW),
                          (PLAN_PRINT_OLD, PLAN_PRINT_NEW)],
                         check_python, slug)
    for path in args.model_reliability:
        changed += patch(path, COLLECTOR_GUARD, [(COLLECTOR_OLD, COLLECTOR_NEW)], check_bash, slug)
    print("  %d file(s) changed" % changed)
    return 0


if __name__ == "__main__":
    sys.exit(main())
