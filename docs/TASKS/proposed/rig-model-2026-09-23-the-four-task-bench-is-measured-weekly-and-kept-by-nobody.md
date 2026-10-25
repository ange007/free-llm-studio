---
id: rig-model-2026-09-23-the-four-task-bench-is-measured-weekly-and-kept-by-nobody
project: free-llm-studio
source: measurement
severity: minor
depends_on: []
evidence:
  - "`/etc/litellm/bench.json` (the four-task bench, `model-score`) is dated 2026-09-04 21:31 on the
    gateway on 2026-09-23. Its only writer is `model-score`'s own command line (`main()` writes `OUT`);
    no timer or service runs it."
  - "The weekly `model-autoroute --apply` does score: `model-refresh` with `SCORE=1` runs
    `model-plan --verify --score`, which loads `model-score` as a module and calls `score_model()` for the
    top candidates without a `bench` value - and keeps the result in memory only. So a week's scoring is
    spent and never lands in the file the catalogue reads."
  - "On 2026-09-20 that scoring died with `KeyError: 'llm7'` (`model-score ask()` knew 8 services, the
    registry 45) and `model-refresh` still returned 0. Fixed 2026-09-23 by
    `rig/.the-weekly-score-dies-on-a-service-it-does-not-list.py` and
    `rig/.the-daily-evidence-run-overwrites-the-usage-file.py` (the crash now fails the apply)."
  - "The size bench (`bench-big.json`, `model-context-bench`) does have a refresher, `model-bench-refresh`
    nightly with `--stale 14 --limit 12 --tools-only`; the four-task bench has no equivalent."
acceptance: "Either `bench.json` gets a writer on a schedule - the weekly scoring persists what it
  measures, or a stale-driven refresh like `model-bench-refresh` exists for it - shown by a record dated
  after the next Sunday apply; or the planner stops reading `bench` and the file is retired, shown by the
  planner's source and a plan that prints no `bench` column."
generated_by: measurement
proposed_on: 2026-09-23
priority: P2
estimate_h: 2
triage: "bench.json still read (modelplan/chain.py:130,611-614; scoring.py:94); model-score:89 only writer; unverified (2026-10-13)"
---

# The four-task bench is measured weekly and kept by nobody

Does `bench.json` need a timer? Not a new one. The weekly apply already pays for the measurement. It
just doesn't keep the result. The smaller change is to make that scoring write what it measured, the
same way `model-context-bench` merges into `bench-big.json`. After that, the file ages at most a week
for the models the planner shortlists.

A separate stale-driven timer would only earn its cost if models outside the shortlist need a current
four-task score, and nothing measured so far shows that they do. The change belongs to whoever owns
`model-plan`'s scoring path, because `model-plan` is where the result is currently thrown away.
