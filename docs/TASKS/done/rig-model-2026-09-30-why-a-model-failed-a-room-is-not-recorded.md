---
id: rig-model-2026-09-30-why-a-model-failed-a-room-is-not-recorded
project: free-llm
source: owner
severity: important
evidence:
  - "Owner, 2026-09-30: 'do not forget to record the reasons models fail, so it can be analysed and we
    understand how to fight it.'"
  - "The reasons found on 2026-09-28/30 were dug out by hand, one room at a time, from canvas events,
    goal records, bridge logs and LiteLLM spend logs:
    - 8f4423be, f54fe6b0 and 6bd9c23a quit within minutes; one said 'No changes... we likely cannot run
      tests' (ServerKit runs them), another 'significant change', blocked;
    - 3c1bfa24 (s03) and 3d17b7a5 (s05) quit at 41-52k prompt tokens per call on a 3,058-line file;
    - pie-js-12 had a class brace deleted, 4 review rounds, red on 28 unloaded test files;
    - pie-js-17 did the opposite of the task;
    - foundation-i18n-15 misreported its e2e counts;
    - vicus-e2e-60 switched the DB driver and committed test artifacts;
    - 00bb4905 ran `composer install --no-dev` in the live tree."
  - "The model is known only per room (goal record `model`). Fix rounds record lane/model since 96573fa (archive: «fix: a fix round that fails once escalates to a smarter lane, and a…»),
    and rigcore.records holds the records. Nothing classifies why a room ended badly, and nothing
    aggregates it."
acceptance: "(1) for every room that ends badly (0 commits; outcome partial, blocked or empty; red run;
  validate FAIL; review asked changes after the last fix round; error), one record is appended to
  /var/lib/review-server/room-failures.jsonl with: task, project, the task's size (files and lines
  touched, largest file read), lane and model per round (from spend logs by the room key), calls,
  prompt tokens p50/p90/max, duration, the room's own last stated reason (its final message, trimmed),
  last error events with codes, tool-error counts, condenser and context-overflow signs, test and validate
  lines, top review findings, and what happened next (retried on which lane, with what result);
  (2) a rule-based classifier tags each record with one or more of: infra, gave-up-early,
  context-exhausted, big-file, tool-misuse, wrong-approach, test-red, validate-fail, review-loop,
  misreport, unsafe-action; (3) a weekly digest per model and lane with counts per class, and the three
  most telling excerpts, as a panel notice plus docs/research/room-failures-<week>.md; (4) a backfill over
  the last 14 days of goal records; (5) the model-outcomes aggregator (fee7bbe (archive: «feat: model-outcomes aggregates what rooms achieved per model (not…»)) reads the same records;
  proven by tests on captured cases (the rooms above) and one live record written for the next bad ending."
generated_by: owner
proposed_on: 2026-09-30
---

# Why a model failed a room is not recorded

Every failure so far was explained by hand, and then forgotten. With a record per failure and a
classifier, patterns become numbers: which model gives up on big files, which one misreports, which
one breaks when tests are red. Numbers decide the countermeasure: a split, outline tools, escalation,
a different lane, or a skill rule.

Build it on rigcore (records, findings) and room-outcome-audit, which already judges endings. Do not
add another reader of the bridge monolith.


Status 2026-09-30: recorder, classifier, audit hook, model-outcomes read side, hourly pass and weekly digest timers installed on 109 and the 14-day backfill run (docs/research/2026-09-30-room-failures-backfill.md). Left in proposed/: no live record yet for a new bad ending was observed, and the first real weekly digest fires Monday.

## Closed 2026-10-11

Built by 4eeb589f (archive) ('the rig records and classifies why a room failed'), fee7bbe2 (archive: «feat: model-outcomes aggregates what rooms achieved per model (not…») and 400f18ec (archive: «feat: model-outcomes credits per lane and route and counts a…») (model-outcomes reads the same records); tests/test_room_failures.py, tests/test_model_outcomes.py. Verified live on 109 (read-only): /var/lib/review-server/room-failures.jsonl holds 411 records (schema v4, the latest written 2026-10-11 with ending, size and lane fields), room-failures.timer and room-failures-digest.timer are enabled (digest last ran 2026-10-05, next 2026-10-12 07:00 UTC); backfill is docs/research/2026-09-30-room-failures-backfill.md.
