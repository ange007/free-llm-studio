---
id: rig-model-2026-09-23-the-daily-evidence-run-overwrites-the-usage-file-the-planner-reads-next
project: free-llm
source: measurement
severity: major
depends_on: []
evidence:
  - "`model-refresh` step 1 runs `model-usage \"$DAYS\"` (`/usr/local/bin/model-refresh:19`). `model-usage`
    (mtime 2026-09-08 22:45, unchanged since) ends by writing `OUT=/etc/litellm/usage.json` with the result
    of `select json_object_agg(g, peak) ...` - a flat `{tier: peak_calls}` map. Re-running that exact query
    read-only on the gateway on 2026-09-23 returned rc 0 and a 99-key object with no `version` key, e.g.
    `{\"nemotron-ultra-nim\": 18, \"agent\": 36, ...}`. The `[!] the peak could not be computed` branch only fires
    on an empty result, so the overwrite happens on every run."
  - "`/etc/litellm/usage.json` is not that file any more. Its live shape is
    `{version: 2, written, history, failures, error, hour, day{rows,totals}, room_share, allowances, cooldowns,
    limits}`, written by `model-usage-json`, which only `model-daily-cap` runs (`OnUnitActiveSec=30min`), plus
    `model-guard`, `chain-audit`, `model-cooldowns`, `provider-audit`, `rig-health` on their own schedules."
  - "`model-plan` reads it through `load_usage()` (`model-plan:166`), which flattens `raw['day']['rows']` into
    `{alias: calls}` and keeps the document under `_raw`. Given the flat map, `raw.get('day')` is `None`, so the
    result is `{'_raw': <flat map>}`: every `load_usage().get(tier)` (`:462`, `:1882`) is 0 and every
    `_raw.get(...)` (`:2695` - allowances, limits) is empty. This is the exact failure the function's own
    docstring says it was written to stop: every lane printing `the role's default (no measurements)`."
  - "`model-refresh` step 5 then runs `model-plan --verify` (`model-refresh:52-54`) seconds later, inside that
    window. The window lasts until the next `model-daily-cap` pass: on 2026-09-22 `model-autoroute-check` ran
    04:49:27-04:50:04 EEST, with `model-daily-cap` at 04:32 and 05:02 - about 12 minutes on the flat file, which
    also covers `model-guard-sweep` (04:55 daily) reading usage.json. `model-autoroute-apply` (weekly, Sun
    05:17) calls the same `model-refresh` (`model-autoroute:263`) before it **installs** the proposal, so the
    weekly routing is planned on zero demand and no allowances."
  - "Separately, the first report section of `model-usage` fails on every run. Its SQL is inside a
    double-quoted `psql -c \"...\"` and contains a `#` comment block with backticks
    (`` `startTime` ``, `` `(now() at time zone 'UTC')` ``) - bash executes those as command substitutions and
    Postgres receives `#` as SQL. `journalctl -u model-autoroute-check` shows the same three lines on all 7
    runs 2026-09-16..22: `model-usage: command substitution: line 17: syntax error near unexpected token
    \\`at'`, `line 18: syntax error: unexpected end of file`, `ERROR: syntax error at or near \"#\"`. The unit
    still reports success, so nothing notified."
  - "Not observed directly: `usage.json` is in `/etc/litellm/.gitignore`, so the 10-minute snapshots never
    captured the flat version. The overwrite is established from the code path plus the reproduced query, not
    from a saved copy of the file."
acceptance: "`model-usage` no longer writes `/etc/litellm/usage.json` (or writes a file of its own name that
  nothing else reads), its first query runs without a shell or SQL error, and a `model-autoroute-check` run's
  journal shows neither the `command substitution` lines nor `ERROR: syntax error at or near \"#\"`. Proven by
  running `model-refresh` (SCORE=0) by hand and showing `usage.json` still carries `version: 2` and
  `day.rows` immediately after step 1 and after step 5, and that `model-plan --verify` in that run prints
  measured per-lane demand rather than `the role's default (no measurements)`."
generated_by: measurement
proposed_on: 2026-09-23
---

# The daily evidence run overwrites the usage file the planner reads next

`model-usage` predates `model-usage-json`. When the richer file took over `/etc/litellm/usage.json` and
`model-plan` learned to read it (`load_usage()`), nobody took the old tool's write away. It still runs
every day, because `model-refresh` calls it first: that is step 1 of `model-autoroute --check` (daily) and
of `model-autoroute --apply` (weekly, the run that installs a routing).

So on every evidence run the order is:

1. `model-usage` replaces the v2 usage document with a flat `{tier: peak}` map.
2. Steps 2-4 refresh reliability, the quality index and the catalogue.
3. `model-plan --verify` plans every lane from that usage file, finds no `day.rows` and no allowances,
   and treats every lane as if nothing had ever been measured on it.
4. Up to 30 minutes later `model-daily-cap` rewrites the v2 document and the rest of the rig sees normal
   numbers again.

The weekly apply uses the plan from step 3. Whatever demand-aware logic `model-plan` has (the `BOOKED`
arithmetic that keeps two heavy lanes off one provider, `primary_share`, the peak per tier as a capacity
floor) cannot act on the one run whose output is actually installed.

The first report section of `model-usage` has also been dead since the 2026-09-08 UTC patch, because the
comment explaining the UTC fix was put inside the double-quoted SQL string, backticks included. That is a
cosmetic loss on its own, but it is why the tool looked broken-and-harmless rather than harmful: the part
that fails prints errors, the part that does damage succeeds quietly.

Two ways out, whichever is smaller: drop the write from `model-usage` (the peak per tier is already in
`day.rows`, which `load_usage()` reads), or point it at a file of its own. Either way the SQL comment moves
out of the quoted string.

## Done, 2026-09-23 - what was chosen, and the proof

The write was dropped, because nothing reads a flat peak map. Installed by
`rig/.the-daily-evidence-run-overwrites-the-usage-file.py`:

- `model-usage` now only prints. The UTC comment is in bash above the queries, not in the SQL. All three
  queries go through one `query` helper (`psql -X -v ON_ERROR_STOP=1`), which records a failure, and the
  script ends with `exit "$rc"`.
- `model-refresh` captures step 1's exit status before the `| tail` and stops with it. It does the same
  for step 5 (`model-plan --verify`), which had the same silent-success shape: on 2026-09-20 the weekly
  planner died with `KeyError: 'llm7'` and `model-refresh` still returned 0. The KeyError itself is fixed
  by `rig/.the-weekly-score-dies-on-a-service-it-does-not-list.py`. Without that fix, this change would
  have turned the crash into a failed Sunday apply.

Proof on the gateway:

- `model-usage 7` by hand exited 0 with 0 error lines, and the usage.json md5 was unchanged afterwards
  (still `version 2`, 60 `day.rows`).
- A copy of the script with one table name broken exited 1 and printed
  `ERROR: relation "LiteLLM_NoSuchTable" does not exist` and `[!!] model-usage: a query failed (psql exit 1)`.
- `SCORE=0 model-refresh` by hand (03:00:28-03:01:34 EEST) exited 0. usage.json read
  `version=2 day.rows=60 allowances=True` at the start, right after step 1, right after step 5, and at the
  end.
- In that run `model-plan --verify` printed measured demand for 6 of 7 lanes: review `peak 444/day`,
  reasoning `338`, code `85`, bulk `85`, plan `18`, fast `14`. Only `plan-paid` printed "the role's
  default (no measurements)", and it has no rows in `day.rows` because it carried no calls: its paid
  purse is stepped off. That result is correct, not the defect.
- The scheduled `model-autoroute-check` at 04:47 EEST finished `success`. Its journal has 0
  `command substitution` lines and 0 `syntax error at or near` lines, against 7 of 7 runs before.
- md5 repo == host: model-usage `91b8544812228dbb376dbc6f47f7f345`, model-refresh
  `7538c93b5f7bfbbc6e87f8e4c45359ca`.
