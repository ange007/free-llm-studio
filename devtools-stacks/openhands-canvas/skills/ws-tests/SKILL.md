---
name: ws-tests
description: 'How a test proves something: red first, then green; the proof comes from the test database,
  not from dev. Applies above all to tests/**, **/tests/**.'
triggers:
- тест
- test
- tests
- phpunit
- artisan
- прогін
- зелений
- червоний
---

# ws-tests

## Red first, then green

A test written after the fix proves that the code and the test agree with each other. That is not the same as
"the breakage is gone": a test fitted to the behaviour is always green.

So for every new or changed test, show **both runs**:

```
before the fix: serverkit_run_tests app=vicus filter=InvoiceEmptyPeriod -> 1 failed
after the fix:  serverkit_run_tests app=vicus filter=InvoiceEmptyPeriod -> 1 passed
```

If there was no red, say so plainly and explain what the test proves then. "I am sure it was failing" does not
count: either there is a line from a run, or there is not.

## The proof comes from the test database, not from dev

The dev database is shared and mutable: earlier runs have already applied migrations to it that the repository
does not contain. That is why it can tell you two contradictory lies at once — `Duplicate column` about your new
migration and `Undefined column` in the tests. This happened on 08-21 and ate half an hour of an agent's work.

## What you are actually using right now

An ordinary run (`sk-run tests <app>`, `serverkit_run_tests`) goes **against the seeded dev Postgres** — the
sqlite lines in `phpunit.xml` are commented out (measured 2026-09-04). Therefore:

* create your own data with factories under `DatabaseTransactions` — it will be rolled back;
* **not** `RefreshDatabase`: it wipes the seeded data the rest of the suite relies on;
* do not re-create anything already seeded (roles, tariffs, companies) — use `firstOrCreate` with the same guard
  the application uses.

An isolated database exists separately: `sk-run --in=<key>` builds a tree with its own. That is exactly the
surface the rule below demands — and it is needed when a task touches **migrations**. Ask for it; do not assume
you are already on it.

The rule: **dev is not a proving surface.** A run counts as proof only on a test database built from scratch by
migrations. If dev and the migrations have diverged, tell me — do not align dev to yourself and do not fit the
migration to dev.
