---
id: rig-model-17-fallbacks-list-dangles-and-duplicates
project: free-llm
source: measurement
severity: minor
evidence:
  - "self-audit, 2026-09-10: `plan-paid-fb1` is a dangling `fallbacks` key, written 5 times over in the live `config.yaml` - not a deployment, not a `model_group_alias`, resolving to nothing. `rig-model-14`'s own execution log claimed 'chain links pointing at nothing afterwards: 0 []' at the time it was written, and that was true then; it is not true now"
  - "`model-plan --check`'s own output names the cause: `plan-paid: 1 fallback position(s) dropped - midchain_unsafe google` - the planner drops the *deployment* for that chain position on every write, but the *chain link naming it* survives the same write, because the two are pruned by different code paths that disagree"
  - "measured across every `config.yaml*` on the gateway by timestamp: `fallbacks` grew from 22-23 rows (all unique) through 09-08, to 83/43 unique at 09-09 02:49, to 141/63, to 92 immediately after `rig-model-14`'s unroute (the only pass that ever shrank it), then 97, 122, 197, and **222 rows / 61 unique by 14:55 today** - file size 21 KB to 33.7 KB over the same span"
  - "`rig-model-15`'s acceptance clause ('chain links pointing at nothing unresolvable') and `rig-model-14`'s closing measurement both describe a zero that the write path does not hold onto - not because either task's fix was wrong, but because neither touched the writer that keeps recreating one link, and neither addressed the separate, larger habit of writing a duplicate row instead of reusing an existing identical one"
acceptance: "model-plan's write path never leaves a fallbacks entry naming something that does not exist, on every write rather than only right after a manual cleanup; and it does not write a `{head: [tail]}` row that is already present, proven by a fallbacks count that stops growing across repeated real passes rather than only shrinking when someone intervenes"
generated_by: measurement
---

# Two small leaks in the same writer, both invisible to a single snapshot

Both `rig-model-14` and `rig-model-15` measured `fallbacks` at zero dangling links and called it done - and
they were right, at the moment they measured. Neither is wrong about what it proved; both are now stale,
because `model-plan`'s write path has two habits neither task addressed:

**It creates a fresh dangling link every time it prunes a deployment.** When `plan-paid`'s chain drops the
`google` position for being `midchain_unsafe`, the code that removes the *deployment* and the code that
removes the *chain link referencing it* are evidently not the same pass - the deployment goes, the
`{"plan-paid-fb1": ["plan-paid-fb2"]}`-shaped row naming it does not. `rig-model-14`'s alias-aware
`unroute_provider()` fix covered removing a provider's own deployments and their references together; it
did not cover the planner's own routine chain-position pruning creating the identical shape of orphan on
its next ordinary run.

**It duplicates rows instead of deduping them.** 222 rows for 61 unique pairs is not one dangling link
repeating - it is the writer appending `{head: [tail]}` again each time it decides that link belongs,
without first checking whether an identical row is already there. The file grew from 21 KB to 33.7 KB over
two days without adding new capability.

## What to do

1. Find the code path that prunes a `fallbacks` chain position for `midchain_unsafe` (or any other reason)
   and make it remove the chain-link row at the same time as the deployment - the way `unroute_provider()`
   already keeps both in step for a provider-level removal, this needs the equivalent for a
   position-level one.
2. Before appending a `{head: [tail]}` row, check whether it (or an equivalent one for the same head) is
   already present, and skip the write.
3. Prove both with repetition, not a single before/after: run the real write path several times in a row
   (the way `model-repair` already does several times a day) and show the row count holds steady rather
   than climbing, and that no run reintroduces `plan-paid-fb1` or its like.

## Why minor, not major

Nothing routes to a dangling link - `llm-verify` and the real lanes all answer - so this costs bytes and
readability, not availability, today. It is worth fixing because it is the kind of drift that made
`rig-model-14`'s and `rig-model-15`'s own "zero" claims quietly wrong within a day, and because 61 unique
rows becoming a habit of writing 200+ is the sort of thing that is cheap now and only gets more expensive
to untangle later.

## Closed 2026-09-10

Both leaks were one predicate, and the file was still growing while this was being read: 222 rows at
14:55 (the measurement in the evidence above), **247** by 15:25, before anything was touched.

### One line held both bugs

`model-plan`'s write block removes what it is about to rewrite. Two adjacent lines disagreed about what
"what it is about to rewrite" means:

```python
    def ours(alias):
        alias = str(alias or "")
        return alias in plan or bool(fb_pattern and fb_pattern.match(alias))

    entries = [e for e in (cfg.get("model_list") or []) if not ours(e.get("model_name"))]
    fallbacks = [f for f in ((cfg.get("router_settings") or {}).get("fallbacks") or [])
                 if not (isinstance(f, dict) and set(f) & set(plan))]      # <- set(plan), not ours
```

`set(plan)` is the **lane names only** (`plan`, `plan-paid`, `code`, …). But the loop below writes a row
for the lane *and one for every link behind it* (`{"code-fb1": ["code-fb2", …]}`), and `ours()` — used on
the very next line for `model_list` — already knows those names. The fallbacks filter did not. So:

* **the duplicates.** Every `<lane>-fbN`-keyed row from every previous run survived the filter and was
  appended again by the loop. Measured on the live file: 46 unique heads, `maxdup=9`. Lane-keyed rows
  (`plan`, `code`, …) were never duplicated — they are in `set(plan)` — which is exactly the fingerprint
  the evidence describes, and the reason the count was 247-for-61 rather than 61-for-61.
* **the dangling row.** `{"plan-paid-fb1": ["plan-paid-fb2"]}` survived the same filter.

### The dangling row's proximate cause is one step further along than the file guessed

The evidence line blames the `midchain_unsafe` prune, and that prune is real and still prints. But it is
not what orphans the row. Traced through a live pass:

1. `plan-paid` plans `gemini-3.6-flash` and one fallback; `twin_first()` puts the `cline_pass` copy of
   `gemini-3.6-flash` at `plan-paid-fb1`; `midchain_unsafe google` drops the google position (`plan-paid:
   1 fallback position(s) dropped`, still printed — correct behaviour, google may *lead* a lane but not
   sit behind one).
2. The **paused-basket** prune (`cline_pass` is paused, by `rig-model-14`) then removes the
   `plan-paid-fb1` *deployment*, and filters the chain **tails** only:

   ```python
   for entry in fallbacks:
       for alias, chain in list(entry.items()):
           entry[alias] = [name for name in chain if name in names]
   ```

   `{"plan-paid": ["plan-paid-fb1", "plan-paid-fb2"]}` correctly loses `plan-paid-fb1`. But
   `{"plan-paid-fb1": ["plan-paid-fb2"]}` is keyed on the name that just went away, and nothing looks at
   **heads** — so the row survives, and the `set(plan)` filter means the next run does not remove it
   either. It is recreated on *every* pass, which is why it had been "written 5 times over".

So the two removals that disagree are the paused/denied deployment prune and the chain-row filter, and
they are now the same write.

### The change: `rig/.fallbacks-dangles-and-duplicates.py`

Three parts, all inside the write, none of them a cleanup step a caller has to remember — `--check` and a
`--apply` without `--write` never reach any of them.

1. **`ours`, not `set(plan)`.** The one-line fix for both leaks: a row keyed on a link this pass writes is
   a row this pass removes. This is the position-level equivalent of what `unroute_provider()` already
   does for a provider-level removal.
2. **`chain_row_absent(rows, head, tail)`** gates both appends (`{alias: chain}` and `{link: tail}`). A
   repeated row is not load balancing — the router reads the first row naming a group and the rest are
   dead weight — so an equivalent row for that head means there is nothing to write. Belt and braces
   behind (1), and it reports when it fires.
3. **`prune_chain_links(cfg)`**, lifted out of `deployments_without_a_key()` — where the identical loop
   lived but **only ran when a key was missing**, and `--check` says 0 missing, which is why nothing ever
   cleaned this up — now also runs **unconditionally at the end of every write**, over all three chain
   lists: it drops a row whose *head* is gone, trims links that are gone, drops a row left empty, and
   dedupes. Placed after `alias_stale_links()` so an alias onto a live group still counts as resolvable —
   `rig-model-14`'s lesson, kept.

Patched by line index with an assertion on all 18 anchor lines before a single edit, `ast.parse` before
installing, `os.replace` after `fsync`, applied to a copy and `diff`ed before the live file
(`diff -q /tmp/mp-copy /usr/local/bin/model-plan` → identical), re-running is a no-op:

```
fallbacks-dangles-and-duplicates: ast.parse OK, 2696 lines -> 2775
fallbacks-dangles-and-duplicates: backup /usr/local/bin/model-plan.bak-fallbacks-dangles-and-duplicates
fallbacks-dangles-and-duplicates: installed /usr/local/bin/model-plan
fallbacks-dangles-and-duplicates: already applied (chain_row_absent is in …) - nothing to do
```

### Proof by repetition, not by one before/after

`rig/.chain-rows-hold-steady.py` measures all three lists, then runs the real write path N times with a
measurement after each. **Six real write passes**, every one writing the live config and restarting the
proxy through `/usr/local/bin/litellm-reload`:

```
pass 0 (before)        deployments=78
  fallbacks                   247 rows    61 unique   46 heads  maxdup=9   dangling=['HEAD plan-paid-fb1']
  content_policy_fallbacks      4 rows     4 unique    4 heads  maxdup=1   dangling=none
  context_window_fallbacks      7 rows     7 unique    7 heads  maxdup=1   dangling=none

-- pass 1..4: model-plan --apply --write --no-verify -> exit 0
   removed 3 deployment(s) of paused basket(s): code-fb1 (cline_pass), plan-fb1 (cline_pass), plan-paid-fb1 (cline_pass)
   1 chain row(s) dropped for naming a deployment that is not in this config
   Wrote /etc/litellm/config.yaml in one step
   Proxy restart: ok
pass 1..4 (after)      deployments=78
  fallbacks                    44 rows    44 unique   44 heads  maxdup=1   dangling=none
  content_policy_fallbacks      4 rows     4 unique    4 heads  maxdup=1   dangling=none
  context_window_fallbacks      7 rows     7 unique    7 heads  maxdup=1   dangling=none

fallbacks rows after each pass: [44, 44, 44, 44]
holds steady across repetition: YES
lists with a dangling link or a duplicate row: none
```

`1 chain row(s) dropped` on **every** pass is the orphan being made and unmade in the same write: the
paused-basket prune still removes the `plan-paid-fb1` deployment, and the row keyed on it no longer
outlives it.

Then two more passes in the exact form `model-repair` calls (`model-plan --tier plan --apply --write`,
which turns verification on by itself — *"writing into the live config -> verifying the candidates with
live calls"*). A per-tier run must **not** rewrite the other lanes' rows, and does not:

```
before        fallbacks 44 rows  44 unique  44 heads  maxdup=1  dangling=none
after pass 1  fallbacks 44 rows  44 unique  44 heads  maxdup=1  dangling=none
after pass 2  fallbacks 44 rows  44 unique  44 heads  maxdup=1  dangling=none
```

`config.yaml`: **35160 -> 25079 bytes**.

### Found while proving it: the router had been reading *truncated* chains

Not a byte-and-readability cost after all. `fallbacks` is a list and LiteLLM reads the **first** row that
names a group, so nine copies of a head were nine copies of whichever chain length happened to be written
first — and for six heads the winner was a **stale, shorter** one. Diffing the effective (first-row) chain
before and after, with no deployment added or removed:

```
head             FIRST row before (what the router read)   FIRST row after
review-fb1       review-fb3,review-fb4                     review-fb2,review-fb3,review-fb4,review-fb5,review-fb6
review-fb2       review-fb3,review-fb4                     review-fb3,review-fb4,review-fb5,review-fb6
review-fb3       review-fb4                                review-fb4,review-fb5,review-fb6
plan-fb1         plan-fb2,plan-fb3,plan-fb4                plan-fb2,plan-fb3,plan-fb4,plan-fb5
plan-fb2/3, reasoning-fb1/2/3, bulk-fb1/2/3, fast-fb1/2    each one link longer
plan-paid-fb1    plan-paid-fb2                             -            (the dangling row)
deployments removed: []   deployments added: []
```

`review-fb1` was skipping `review-fb2` entirely and stopping two links early. Every one of the 15 changed
rows got **longer and correct**; none got shorter. So the duplication was quietly costing chain depth on
the exact lanes `rig-model-15` was about, which is worth recording against this file's own "why minor".

### The other two chain lists

Measured directly rather than assumed. `content_policy_fallbacks` (4 rows) and `context_window_fallbacks`
(7 rows) were **already clean** — 4/4 and 7/7 unique, no dangling head or link, before and after. They do
not duplicate because the planner never writes them at all; it only ever *filters* them, and only inside
`deployments_without_a_key()`. That is precisely why they were one missing key away from the same defect:
a lane's chain shortening would have left them naming a deployment that is gone, with nothing to notice.
`prune_chain_links()` now covers all three on every write, so the exposure is closed rather than merely
absent today.

### Acceptance, clause by clause

**"never leaves a fallbacks entry naming something that does not exist, on every write rather than only
right after a manual cleanup"** — `dangling=none` on all three lists after each of six consecutive real
writes, including the two that ran the per-tier `model-repair` command. The orphan is created and removed
inside the same pass (`1 chain row(s) dropped`, every pass). No manual cleanup was run at any point.

**"does not write a `{head: [tail]}` row that is already present, proven by a fallbacks count that stops
growing"** — `maxdup=1` and `rows == unique == heads == 44` after every pass; `[44, 44, 44, 44]`. The
control is the file's own history, measured rather than contrived:
22 → 83 → 141 → 92 → 97 → 122 → 197 → 222 → **247** under the old writer, on ordinary runs.

**`model-plan --check`** — exit **0**:

```
  keys: 7 name(s) asked for by the config, 7 in /etc/litellm/.env, 0 missing
  every deployment reads a key that exists
  every tier has a head, and every deployment reads a key that exists; nothing was written
```

**`llm-verify`** — exit 0, all 13 aliases answer, `plan` and `plan-paid` among them (they are in its
`ALIASES` now; `rig-model-14`'s note that they were not is stale):

```
plan 1.5s  plan-paid 1.3s  reasoning 0.4s  review 10.9s  bulk 3.3s  mistral 3.0s  devstral 7.7s
agent 1.4s  fast 0.5s  code 1.9s  gemini 0.9s  vision 4.5s  smart-reserve 39.0s
```

Honest note: the **first** `llm-verify` after the change had `review FAIL … HTTP Error 429`. It ran
immediately after four back-to-back planner passes, each of which verifies candidates with live calls
against the same NIM account that heads `review`; the account's 40 rpm was spent. A minute later the same
lane answered in 10.9 s. `review`'s own chain row is byte-identical before and after (see the table
above) and no deployment changed, so the 429 was spent allowance rather than this change — recorded
rather than re-run into silence.

**Proxy** — `litellm-reload` was the only door on all six passes; `active`, `/health/readiness` **200**,
`{"status":"healthy","db":"connected"}`.

**No dangling reference in any of the three lists** — `chain-audit` turned out to be the wrong tool for
this clause: it reports routing rules (`identical routes in the config: code, plan, reasoning, review`,
`code: the primary calls tools only 0.67 times out of 3` — both pre-existing, both separate questions)
and does not check reference integrity at all. `rig/.chain-rows-hold-steady.py measure` is the check for
this, carrying `rig-model-14`'s definition: resolvable means a deployment group **or** a
`model_group_alias` key.

Backups: `/usr/local/bin/model-plan.bak-fallbacks-dangles-and-duplicates`,
`/etc/litellm/config.yaml.bak-fallbacks-dangles-and-duplicates`.

### Found on the way, not fixed here

* **`chain-audit` does not audit references.** Its name promises the check this task needed and the tool
  does something else. Either it should grow a dangling-reference section (the 30 lines in
  `.chain-rows-hold-steady.py`) or the two concerns should be named apart. Worth its own line.
* **Four identical routes.** `chain-audit` reports `code, plan, reasoning, review` resolving to the same
  route, and `code`'s primary calling tools 0.67 times out of 3. Pre-existing, unrelated to this writer,
  and a real availability question rather than a cosmetic one — a separate task.
