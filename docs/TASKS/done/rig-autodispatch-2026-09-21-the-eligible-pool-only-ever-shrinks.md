---
id: rig-autodispatch-2026-09-21-the-eligible-pool-only-ever-shrinks
project: free-llm
source: measurement
severity: major
evidence:
  - "measured on the devtools host 2026-09-21, from `rig-autodispatch`'s own first live runs: of 32 open
    task files across all projects, **10 are permanently ineligible for a machine** because
    `room-outcome-audit` once recorded a room on them that left the file untouched - `pie-js-02`,
    `pie-js-04`, `pie-js-14`, `pie-js-15`, `pie-js-16`, `poster-gen-01`, `foundation-i18n-15`,
    `foundation-test-11`, `kontrl-ts-16e`, `vicus-e2e-60` (`told`/`retried`/`replaced` in
    `/var/lib/review-server/room-audit.json`)"
  - "the rule producing that is correct and deliberate: room-outcome-audit's own docstring says a second
    empty run on a task `is a different problem and wants a person`, and `kontrl-ts-16e` is the named case
    in the owner's brief - it failed twice and was dispatched a third time by a person, which is exactly
    the judgement a scheduler must not make"
  - "but nothing ever clears those three maps. They are keyed by task id and written only by
    `room-outcome-audit`; there is no path in the rig - no panel action, no script, no timer - that removes
    a task from `told`, `retried` or `replaced` once it is there. `grep -n 'told\\[' `, `retried.pop`,
    `replaced.pop` over `/usr/local/bin/room-outcome-audit`: no deletion anywhere"
  - "so the set of tasks a machine may pick is monotonically non-increasing, while the set of *open* tasks
    is not: the 10 above are all still genuinely open, several are `major`, and a person fixing whatever
    made the room produce nothing has no way to say so"
  - "the eligible list on 2026-09-21 16:46 UTC was 10 tasks and falling; two of the five projects
    (`components/poster-gen`, and `vicus` while its room sits in `error`) had zero eligible work"
acceptance: "a task a person has looked at can be returned to the machine-eligible set, and doing so is
  recorded with who did it and when - either an action on the panel's task page, or a documented edit to
  the task file that `rig-autodispatch` reads as 'a person has cleared this'. Measured by: pick one of the
  ten named above, clear it, and show `rig-autodispatch --dry-run` listing it as eligible in the run
  immediately after, with the clearing visible in `actions.log`."
generated_by: analysis
---
# The tasks a machine may pick only ever get fewer

## Why

`rig-autodispatch` refuses a task that `room-outcome-audit` has already recorded as worked-and-untouched.
That refusal is right: the rig's characteristic failure is a room that says `finished` having written
nothing, and re-sending such a task by machine is how the same failure repeats for free. The owner's own
brief names `kontrl-ts-16e-vue-components-lang-ts` - two failures, a third dispatch by a person - as
precisely the call a scheduler must not make.

The problem is the other half: there is no way back. A person who investigates why a room produced
nothing, fixes the lane, splits the file, or simply decides the task is fine after all, cannot tell the
machine that. The task stays a person's job forever, and the pool the scheduler draws from can only
shrink. On the first day, 10 of 32 open tasks were already out.

## What this is not

Not a request to relax the rule, and not a request to auto-expire it after N days - "a room failed on this
three weeks ago" is not evidence that it will not fail again, and an expiry would quietly re-create the
loop the rule exists to prevent. The missing thing is a *person's* signal, recorded like every other
action on this rig.

## Where to look

* `/usr/local/bin/room-outcome-audit` - writes `told`, `retried`, `replaced`; nothing deletes.
* `/var/lib/review-server/room-audit.json` - the three maps, keyed by task id.
* `/usr/local/bin/rig-autodispatch`, `audit_verdicts()` and `judge_task()` - where the refusal is made and
  where the reader of any new signal would go.
* `/usr/local/bin/review-server`, the task detail page - the place a person is already looking when they
  would want to press this.

## Done 2026-09-21

**What clears a mark.** A dated `cleared_on:` line in the task file's own front matter - the file a person
is already reading when they decide a mark is stale, the same mechanism `blocked_on:` already uses. Not
just an edit: `room-outcome-audit` now timestamps every `told`/`retried`/`replaced` entry it writes
(`{"cid": ..., "at": time.time()}` in place of a bare cid, via a new `mark()` helper; `_mark_cid()` reads
either shape back so the two once-per-task comparisons that used `== cid` still work against the new
shape), and `rig-autodispatch`'s `judge_task()` only treats the mark as cleared when `cleared_on:` is dated
**on or after** it - an edit that merely touches the file (a MEGA resync, a rig-scan pass) carries no date
of its own and clears nothing. A legacy mark (every one live on 2026-09-21, written before this shipped)
reads as `"at": 0`, so any dated `cleared_on:` clears it - the honest answer for a mark whose age was never
recorded.

**Whether a mark ages.** No - argued against, not just left out. The filed task itself was right that three
weeks of elapsed time is not evidence a failure will not repeat, and a clock-based expiry would quietly
re-create the loop the rule exists to stop. What ages a mark out here is not time, it is evidence: a
`cleared_on:` postdating the mark. A task that fails again after being cleared gets a fresh, later `"at"`
the next time `room-outcome-audit` marks it, and the old `cleared_on:` line no longer postdates that one -
so clearing is per-incident and self-expiring against a new failure, without ever trusting a calendar.

**Re-admission is never silent.** A re-admitted task carries a `[re-admitted: ...]` note in the eligible
listing, and an actual dispatch onto one tells `rig-notify`, marked `rig-autodispatch/1` and dated -
proved below without ever letting a real dispatch fire (the switch stayed `on` throughout; every check used
`--dry-run` or a read-only `AUTODISPATCH_MAX_ACTIVE` override, which changes nothing except what this one
process is willing to print).

**The pool count.** Added to every run that reaches task enumeration - `pool: N open task(s) across P
project(s) - E eligible, H held, A excluded by an uncleared room-outcome-audit mark, O excluded for other
reasons` - moved ahead of the "every lane is taken" refusal, because that refusal is the rig's *normal*
state (two reviewer rooms running is typical) and the old code returned before ever building this count on
exactly the ticks it would have been most worth seeing.

### Measured

Pool on 2026-09-21 ~20:47 UTC, before either patch (`rig-autodispatch --dry-run`, `AUTODISPATCH_MAX_ACTIVE`
override, nothing sent): **35 open tasks, 16 eligible, 3 held, 11 excluded by an uncleared audit mark, 5
other.** (The pool had grown from the 32/10 measured when this was filed - `vicus-arch-46-task-edit-split`
had picked up a `told` mark in the meantime, and three more projects had filed their first task each - the
shrink-only direction the filed task named is real and ongoing, not a one-off count.)

Read all eleven audit-marked-and-still-open tasks' own execution logs in full before touching anything.
Three had real, measured, verified work landed since the mark that had nothing to do with the failure the
mark records - cleared, each with the specific evidence quoted into its own `cleared_on:` line:

* `pie-js-15-a-placed-object-is-a-dead-end` (critical) - the plugin-side render hook and the five-mode
  preview geometry defect are built and measured (443 tests, coverage up, `verify:release` green); what is
  left is explicitly-scoped element-side integration, not a repeat of the empty room.
* `foundation-test-11-inverted-coverage` (major) - six root-cause defects diagnosed and fixed (a wrong
  alias depth, a shadowed `@casl/ability` alias, an uninstalled `VueI18n` plugin, a crashing `vitest`
  install worked around), 118 tests now pass across four packages; `php-foundation` coverage is real,
  separate, remaining work.
* `foundation-i18n-15-locales-in-the-boot-bundle` (minor) - the eager/lazy double-import that made the
  original room produce nothing is fixed and measured (both apps build with 0 locale warnings, one locale
  chunk per visit); what is left is one named, narrower spec in a sibling task file.

Pool immediately after, same run shape, nothing else changed: **35 open tasks, 19 eligible, 3 held, 8
excluded by an uncleared audit mark, 5 other.** `pie-js-15` sits first in the eligible list (critical,
`owner-report`) carrying `[re-admitted: cleared_on: 2026-09-21 by v.borisenko@expoplatform.com - ...]`, and
is the task `--dry-run` says it would dispatch, printing the re-admission note on its own line exactly as
designed. `foundation-test-11` and `foundation-i18n-15` both left the "not eligible" list the same run.
Verified idempotent (`.rig-autodispatch-clears-an-audit-mark.py` and
`.room-outcome-audit-marks-carry-a-timestamp.py` both report "already installed" on a second run), and
`room-outcome-audit.timer`'s own next scheduled tick (20:51:52 UTC, no manual trigger) ran the patched code
against the live rooms with no crash and no disturbance to either running room.

### Left for a person, and why - the other eight

* `kontrl-ts-16e-vue-components-lang-ts` - the named case in the owner's own brief (two failures, a third
  dispatch is a person's call). Its file carries no execution log at all, no evidence anything changed.
  Not cleared.
* `pie-js-02-refactor-to-modern-library` - **its own file says it is done**: "## Closed 2026-09-10 - All
  phases completed and verified... 443 unit + 335 e2e passed... ready to merge", on branch
  `openhands/c55b54bc-1e9d-4f35-b016-4842d5e1fa1b`. It was never moved to `done/` and still carries a stale
  audit mark. Re-dispatching it would be wrong, not merely unnecessary - a person should verify and close
  it. (It would also still fail `rig-autodispatch`'s own `MAX_WORDS` gate even cleared - 8905 words - so
  clearing it here would not have changed what it can do, only what it says why.)
* `pie-js-04-pie-path-event` - a small, cleanly-specified task with no execution log and a `told` mark from
  a room whose *lane was fine* (not a lane-retry `retried` mark) - the more concerning kind of empty run.
  No positive signal to act on; worth a person reading why a clean task produced nothing.
* `pie-js-14-the-layer-model-question` - the decision it asks for is **already recorded in the file's own
  prose** ("The decision (B) and the archaeology above are both settled"), but the front-matter
  `acceptance:` field still literally reads "a decision recorded here" - `rig-autodispatch`'s own
  `WANTS_A_PERSON` regex (calibrated against this exact file) would keep it excluded even cleared. A person
  needs to update the acceptance wording to describe the first increment, not the decision; only then does
  clearing the mark do anything.
* `pie-js-16-one-class-with-270-members` - no execution log, and the file's own text says it should not
  start "while another agent is inside the file" - real coordination risk right now, with `pie-js-02` and
  `pie-js-15` both mid-or-just-landed in the same tree.
* `poster-gen-01-warnings-in-the-png` - one execution-log entry claims two fixes made, but the same entry's
  own measurement (`curl` against the demo) returned a 404 and an HTML page, not a PNG - the claim was never
  actually verified against a running demo. Ambiguous; not cleared.
* `vicus-arch-46-task-edit-split` - no execution log; the mark itself is new since the task was filed
  (2026-09-21 16:46 UTC measured 10, this pass measured 11 - this is the eleventh).
* `vicus-e2e-60-twenty-eight-red-after-yesterdays-work` - no execution log of its own; a *different* task
  file's log (`foundation-i18n-15`) independently confirms the 28-red baseline this file names is still
  current. No evidence the failure is resolved.

Deployed with `rig/.rig-autodispatch-clears-an-audit-mark.py` and
`rig/.room-outcome-audit-marks-carry-a-timestamp.py` (same discipline as every other patch here: `ast.parse`
before install, marker check, mode preserved, one backup each - `.bak-clears-an-audit-mark` and
`.bak-marks-carry-a-timestamp` - verified post-install the live file carries the change and differs from
its own backup, and both scripts report "already installed" on a clean second run).
