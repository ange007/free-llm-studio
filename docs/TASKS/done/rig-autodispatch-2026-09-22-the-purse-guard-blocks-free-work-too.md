---
id: rig-autodispatch-2026-09-22-the-purse-guard-blocks-free-work-too
project: free-llm
source: measurement
severity: major
depends_on: []
evidence:
  - "rig-autodispatch has refused every dispatch since at least 2026-09-21T23:51 with `refusing: the
    paid purse is 97% through its monthly window (limit 95%)`. Confirmed against the live snapshot
    (`/mnt/mega/free-llm/devtools-stacks/litellm/usage.json`, version 2, 4 min old at read time):
    `monthly: {percent: 97.0, resets_at: 2026-10-11}`. Not stale, not a bug in the reader - the paid
    purse genuinely has almost nothing left for 19 more days."
  - "Every free provider in the same snapshot shows `percent: 0.0` for the day - google, github_copilot,
    groq, llm7, mistral, nim, ollama, openrouter-free all have their full day's capacity untouched."
  - "`budget_ok()` in /usr/local/bin/rig-autodispatch checks the purse windows (rolling/weekly/monthly)
    **before** it ever looks at free-provider headroom, and returns False on the first window at or
    above PURSE_MAX_PCT (95). So a monthly purse at 97% blocks dispatch outright, regardless of how
    much free capacity sits unused the same minute."
  - "The module's own comment on PURSE_MAX_PCT says the opposite is intended: \"Free lanes carry the
    work, so this is a backstop rather than the main gate, and it is set where it stops a genuine
    emergency only.\" A monthly purse running out with free lanes fully available is not the emergency
    that comment describes - it is the ordinary, expected shape of a rig that mixes paid and free
    providers."
acceptance: "with the paid purse deliberately over 95% and a free provider showing full day headroom in
  the same snapshot, rig-autodispatch dispatches a room onto the free provider rather than refusing -
  proven by a live dispatch, not by reading the code."
generated_by: measurement
proposed_on: 2026-09-22
status: done
outcome: "fixed same day, commit 7fc99d3 (archive) ('fix: the purse only blocks when free capacity is gone too'):
  free headroom is decided first, the purse is consulted only when free capacity is gone too. Proven
  live in the commit itself: the very next run dispatched room 56a1145e from a pool of 12 eligible
  tasks. The later per-lane rewrite (e6bbcdd (archive: «fix: the budget gate refuses per lane, and can refuse at all»), already closed in this same pass) explicitly preserves
  this behaviour in its own text: 'a spent purse still cannot block a lane whose free links have room;
  it only decides the case where a paid link is the last one left.' Re-read 2026-09-27:
  devtools-stacks/host-scripts/rig-autodispatch at origin/main (budget_ok(), line ~651) still reads the
  purse but only uses it to gate a lane whose free links are gone (line ~765: 'if paid and spent_purse'),
  never to block a lane that still has a free link - the exact behaviour this file asked for."
---

# The purse guard stops all dispatch, not just paid dispatch

`budget_ok()` treats the paid purse and free-provider headroom as two independent all-or-nothing gates
in sequence, when the purse should only gate *paid* dispatch. Right now the rig is fully able to run
free-lane work - every free provider shows 0% of its day spent - and nothing is being dispatched, for 19
more days, because a completely separate number crossed 95%.

## The fix

`budget_ok()` needs to know which lane a candidate task would actually run on before it can decide
whether the purse applies. Two shapes are possible:

* if dispatch always tries free providers first and only reaches for a paid one on exhaustion, the purse
  check belongs **after** the free-headroom check, not before it - swap the order, and the function
  returns True whenever free headroom exists, purse or no purse;
* if some tasks are pinned to a paid lane specifically, the purse check should apply only to those, and
  free-lane tasks should bypass it entirely.

Either way, the comment already states the intended behaviour ("free lanes carry the work") - the code
does not yet match it. This was written the same day the purse guard was added and nobody has been
dispatched against it in this shape until now, which is presumably why the mismatch went unnoticed.
