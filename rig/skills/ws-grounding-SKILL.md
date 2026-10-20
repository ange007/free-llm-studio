---
name: ws-grounding
description: >
  Before writing code against a class, a method or a namespace — make sure it exists. Plus two boundaries
  that each cost a whole run: a task is closed by a green run, and only what the task names may be
  changed.
triggers:
- use
- namespace
- клас
- class
- mock
- Mockery
- shouldReceive
- тест
- test
- done
- закрити
- закрито
---

# First make sure it exists

## What happened on 2026-09-04

A task about covering the console commands came back with seven test files. **Three of the seven** were
written against code that does not exist:

```php
use Illuminate\Console\Commands\NotifyClientDigests;   // our class, an invented namespace
use App\Models\RouteProgressService;                   // this is a Service, not a Model
$company->shouldReceive('notifyMissedRoutePoints')     // mocking an Eloquent model
$command = new RunWeatherTriggers();                   // a command is not created with new
$command->handle();
```

The run: **10 failures out of 22**. Not one of them was a disagreement about behaviour — every single one
was something named wrongly.

The same day, in a different task, a test hit `'/api/admin/tariffs/{$tariff->id}'` **in single quotes**.
In PHP that is literal text, not a value: the request went to a non-existent address, got a 405, and the
test "a non-admin cannot edit a tariff" failed as though it were checking access. The worst part is not
the red test: with double quotes it would have gone **green while checking nothing** — a 405 on a
non-existent route is never a 403.

## The rule

**Every name you write, find in the repository first.** Not "recall" — find:

```bash
rg -n "class NotifyClientDigests" kontrl/app          # where it actually is
rg -n "function summary" kontrl/app/Services          # whether the method exists and what it takes
sed -n '1,40p' kontrl/app/Console/Commands/RunWeatherTriggers.php   # what it does
```

This is cheaper than a run: one command takes a second, the full set a minute, rewriting a file half an
hour.

Separately, the typical traps of this stack:

* **an Eloquent model cannot be mocked.** `Company::shouldReceive()` throws `BadMethodCallException` — it
  is a row in the database, not a service. Use a real row from a factory;
* **a command is run through `Artisan::call('signature')`**, not `new Command()`. Without the container it
  has neither options nor output;
* **our classes live in `App\`.** `Illuminate\Console\Commands\*` does not exist in Laravel at all;
* **`Notification::route('mail', $address)`** is checked with `assertSentOnDemand`, not `assertSentTo` —
  the recipient here is not a `User`.

## A mechanical check — do not rely on attention

```bash
node libs/@foundation/tools/php-grounding.cjs            # all of app/ and tests/ in both applications
node libs/@foundation/tools/php-grounding.cjs kontrl/tests
```

It finds exactly what we tripped over: a namespace that does not resolve to a file; a vendor namespace
holding **our** class's name; a mocked model; debugging `dd()`/`dump()`/`Log::error()` left in tests. The
run takes a second and needs no vendor directory: every answer is in the repository itself.

Run it **before** asking for a test run. Zero findings — and only then start the suite.

# A task is closed by a run, not by a word

A task file moves into `docs/TASKS/done/` **only** when its end carries:

1. a `## Closed <date>` section;
2. **the run's line** — what the command actually printed (`Tests: 430 passed`, `140 passed`,
   `---EXIT:0---`);
3. **the before/after numbers** from the same counter the acceptance criterion names.

In one day four tasks moved into `done/` without this, and one of them **with four red tests**. The work
was mostly good; what was missing was exactly the line that says it works.

```bash
node libs/@foundation/tools/task-proof.cjs           # which closed tasks have no proof
node libs/@foundation/tools/task-proof.cjs --strict  # non-zero exit code if any exist
```

If the run is red — **do not close it**. Write down what exactly is red and stop: an open task with an
honest failure line is more useful than a closed one in an unknown state.

# The task's boundary is hard

Only **what the task names** may be changed. Something nearby looks wrong — that is a **separate task** in
`docs/TASKS/`, not a fix in passing.

This is not about style. A task about two panel pages ended with an edit to `routes/api.php`: `guest`
added to `login`/`register`, `auth:api` to `refresh-token`. Nobody asked for it, and on the sign-in funnel
such an edit is a direct risk. It was rolled back **together with the useful part of the same work**,
because separating somebody else's guesswork costs more than redoing it.

Before stopping, look at what you touched:

```bash
git status --porcelain          # are there files here the task does not name
git diff --stat
```

If there are — say so plainly in the report instead of leaving it silently.
