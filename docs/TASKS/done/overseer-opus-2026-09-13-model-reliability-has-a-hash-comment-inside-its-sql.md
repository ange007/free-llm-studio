---
id: overseer-opus-2026-09-13-model-reliability-has-a-hash-comment-inside-its-sql
project: free-llm
source: overseer-opus-pass
severity: minor
evidence:
  - "It fails inside the weekly re-plan, in the journal, every time. `journalctl -u model-autoroute-apply`, 2026-09-13: `05:19:25 model-autoroute[6540]: /usr/local/bin/model-reliability: command substitution: line 20: `(now() at time zone 'UTC')'` / `05:19:25 ... line 21: syntax error: unexpected end of file` / `05:19:25 ... ERROR:  syntax error at or near \"#\"` / `05:19:25 ... LINE 7: # The spend log's  is naive UTC while this database's sessio...`"
  - "The cause is a `#` comment block placed **inside** the double-quoted SQL string passed to `psql -c`, at `/usr/local/bin/model-reliability` lines 20-23. SQL comments are `--`, not `#`, so Postgres rejects the statement; and the comment text contains backticks (`` `startTime` ``, `` `(now() at time zone 'UTC')` ``, `` `now()` ``), which bash evaluates as command substitution before psql ever sees them."
  - "The dropped word in the error message is the proof that bash ate them: the file says ``The spend log's `startTime` is naive UTC``, and the journal shows `The spend log's  is naive UTC` - `` `startTime` `` was substituted away."
  - "Blast radius is bounded and measured. The two broken statements are the **display** queries (`== provider reliability over N days` and `== request size per tier`). The machine-readable outputs are written by separate `psql -Atc` calls further down (lines 46-62) which have no such comment, and they succeeded: `/etc/litellm/reliability.json` (mtime 2026-09-13 05:18:43) contains real data - `{\"mistral\": {\"calls\": 3276, \"ok_rate\": 0.989}, \"openai\": {\"calls\": 4197, \"ok_rate\": 0.927}, \"nvidia_nim\": {\"calls\": 9659, \"ok_rate\": 0.855}, \"openrouter\": {\"calls\": 10158, \"ok_rate\": 0.415}, ...}`."
  - "The script has no `set -e` (only `set -u`, line 13), so the failure does not propagate and `model-autoroute-apply` carried on to install a new config."
acceptance: "`pct exec 104 -- model-reliability 7` prints both tables (`== provider reliability over 7 days` and `== request size per tier`) with rows in them, and its output contains no `syntax error` and no `command substitution` line. `/etc/litellm/reliability.json` and `/etc/litellm/tokens.json` keep their current shape after the run."
generated_by: overseer-opus-pass
proposed_on: 2026-09-13
---

# `model-reliability` puts a `#` comment inside its SQL, so two of its three outputs die on every run

Four lines in the weekly re-plan's journal, every week:

    /usr/local/bin/model-reliability: command substitution: line 20: `(now() at time zone 'UTC')'
    /usr/local/bin/model-reliability: command substitution: line 21: syntax error: unexpected end of file
    ERROR:  syntax error at or near "#"
    LINE 7: # The spend log's  is naive UTC while this database's sessio...

A four-line comment explaining a genuine and subtle timezone trap was written **inside** the SQL string:

    where "startTime" > (now() at time zone 'UTC') - interval '$DAYS days'
    ...
    # The spend log's `startTime` is naive UTC while this database's session is local time (+03).
    # Every window over that column therefore uses `(now() at time zone 'UTC')`:
    ...

Two things go wrong at once, which is why the error output looks garbled:

1. `#` is not a SQL comment. Postgres sees it as part of the statement and rejects it.
2. The comment contains backticks, and it sits in a **double-quoted** bash string, so bash runs them as
   command substitution before `psql` is invoked. That is what produces the two `command substitution`
   lines — and you can see it worked, because the journal's echo of the comment reads
   `The spend log's  is naive UTC`: the `` `startTime` `` has been substituted out of existence.

## Why this is minor and not major

Because the part that feeds the planner still works. The JSON outputs come from separate `psql -Atc`
calls further down that carry no comment, and `/etc/litellm/reliability.json` has real content written by
this very run:

    {"mistral": {"calls": 3276, "ok_rate": 0.989},
     "openai":  {"calls": 4197, "ok_rate": 0.927},
     "nvidia_nim": {"calls": 9659, "ok_rate": 0.855},
     "openrouter": {"calls": 10158, "ok_rate": 0.415}, ...}

So the ranking is not corrupted. What is lost is the human-readable half — the two tables a person runs
this tool *for* — and what is gained is four alarming lines in the journal of the job that rewrites the
entire routing table. On a night when that job also printed
`[!] the provider registry could not be read`, the noise is not free.

## An aside worth keeping

`openrouter` at `ok_rate 0.415` over 7 days and 10158 calls is the worst reliability figure on the rig,
and openrouter currently leads the `code` tier (`openrouter/inclusionai/ling-3.0-flash-fin:free`). That
number came out of this tool's working half. It is not this task's business, but it is the kind of thing
the broken table would have put in front of a person once a week.

---

> A draft, not a task. Written by an Opus overseer pass on 2026-09-13 by reading the installed script and
> the live journal on LXC 104, not from a digest. Nothing was modified.

## Resolution, 2026-09-14

The `TRIAGE-2026-09-14.md` footnote on this draft found a real discrepancy: the committed mirror
(`devtools-stacks/litellm/model-reliability`, at `99660f8` (archive: «rig-model-46: a day is one observation, and it belongs to a deployment»)) had a plain `now() - interval` query with no
`#` comment at all, contradicting the draft's own live journal evidence. Resolved by direct comparison
before touching anything, per that footnote's own instruction.

**Both sides were checked live, not assumed.** `md5sum` on the mirror (`eda52355...`) vs. the live file on
LXC 104 via `ssh root@192.168.1.152` → `pct exec 104` (`be36f29f...`) confirmed they differed. A full diff
showed two independent things tangled together:

1. **The bug was real and live**, exactly as the draft described: a four-line explanatory comment (`# The
   spend log's \`startTime\` is naive UTC...`) sat *inside* the double-quoted SQL string of the first
   `psql -c` call, between the `select` list and the `from` clause. Reproduced live before touching
   anything: `pct exec 104 -- /usr/local/bin/model-reliability 7` printed the identical four journal lines
   the draft quoted (`command substitution: line 20/21`, `ERROR: syntax error at or near "#"`, `LINE 7: #
   The spend log's  is naive UTC...` with `` `startTime` `` eaten by command substitution) and the first
   table never printed.
2. **The mirror was stale in a different way, not wrong**: the live host had already been hand-patched
   (backups on the host: `model-reliability.bak-reliability-by-deployment-and-recency`, `.bak-utc`, dated
   around the same 2026-09-13 17:44 session that produced commit `99660f8` (archive: «rig-model-46: a day is one observation, and it belongs to a deployment»)) to fix a real timezone bug -
   using `(now() at time zone 'UTC')` instead of naive `now()` in *all four* of the file's queries, not
   just the one `99660f8` committed (the day-by-day block). That timezone fix itself was correct and never
   broke anything; only the explanatory comment describing it was misplaced inside the quoted string. The
   mirror's plain `now() - interval` in its first four queries (the thing the triage footnote noticed) was
   this same undercommitted fix, not a sign the bug was already resolved.

**Fix applied to both, matching the pattern used elsewhere this session:** backed up the live file first
(`/usr/local/bin/model-reliability.bak-pre-hashcomment-fix-20260914`, md5-verified equal to the pre-fix
live file), moved the four comment lines out of the SQL string to sit as ordinary bash comments immediately
above the `psql` call (matching the file's own convention elsewhere, e.g. the `rig-model-46` comment block
before the daily-buckets query), deployed via `pct push 104` (755, root:root preserved), and verified with
a real run: `pct exec 104 -- /usr/local/bin/model-reliability 7` printed both tables with rows
(`== provider reliability over 7 days` - 9 providers; `== request size per tier` - 12 tiers), `bash -c
'... 1>/tmp/mr.out 2>/tmp/mr.err; echo EXIT:$?'` returned `EXIT:0` with **zero** occurrences of `syntax
error` or `command substitution` in either stream, and `/etc/litellm/reliability.json` /
`/etc/litellm/tokens.json` kept their existing shape (`_meta`, `_daily`, per-provider `ok_rate`/`by_day`,
per-tier `in`/`out` - confirmed by loading both with `python3 -c "json.load(...)"` on the live host).

The mirror was then updated to be byte-identical to the fixed, deployed live script (`diff` empty,
`bash -n` clean) - carrying forward both the comment-placement fix and the previously-uncommitted timezone
fix in the first four queries, so this drift does not resurface the next time either side is read as truth.

Acceptance criterion met as written. Moved to `docs/TASKS/done/`.
