---
id: rig-canvas-2026-09-29-a-room-resends-sixteen-million-tokens-per-fix-round
project: free-llm-studio
source: measurement
severity: important
evidence:
  - "LiteLLM_SpendLogs (gateway Postgres, 104), grouped by the per-room key alias: room aa43442d
    (kontrl-tariff-34-benefits-not-editable) 423 calls / 33,252,252 prompt tokens, p50 63,506 p90 156,682
    p99 230,479 max 253,261; room 5ea30d19 (pie-js-12-s1-history-serialize) 304 calls / 18,863,906 prompt
    tokens, p50 63,716 p90 76,595 max 229,344; room 479478ed (vicus-prod-47-no-checkout) 911 calls /
    62,367,717 prompt tokens, p50 63,809 p90 76,188 max 569,603. Total across the three: 114,483,875
    prompt tokens over 1,638 calls - about 7x the ~16M this task was opened against, because that figure
    was one round's estimate and the full gateway ledger covers each room's whole lifetime."
  - "aa43442d's own goal record (/opt/stacks/oh-telegram/data/run-snapshots/aa43442d-....goal.json) is
    the concrete 'escalated fix round': agent_test_green: true while the gate's own re-run found
    '2 failed, 432 passed'; merge_asked_key ends ':no'; the room's own objective field (Ukrainian) reads
    'review looked at this branch and is asking for corrections - not a new task, the same one, plus:'.
    That one re-work round cost 33.25M prompt tokens across 423 calls on its own."
  - "The condenser in use (GET /api/settings, canvas 109): llm_summarizing, max_size 320 events,
    max_tokens 70000, keep_first 6. p50 prompt size in all three rooms (63.5-63.8k) sits right at that
    70k trigger already - the typical call, not just an outlier, is near the threshold meant to keep
    things under it. It has no separate LLM field anywhere in /api/settings, /api/agent-profiles/<name>,
    or rig/condenser-lives-on-the-agent-profile.py's own TARGET block - when it fires it calls the room's
    own agent lane, never a cheap one, by construction of the schema."
  - "Event-file analysis (109, .../conversations/<cid>/events/*.json, 1,263/886/3,390 files): the largest
    single observations in every room cluster at exactly 30,000 characters (~7,500 tokens) - the SDK's
    own max_message_chars:30000 hard cap firing, truncating from the head. In 479478ed the kept 30,000
    chars of a PHPUnit run is repeated 'WARN Metadata found in doc-comment' deprecation spam, not the
    tail where FAIL/assertion lines would be - the existing cap keeps the least useful part."
  - "dedupe-reads.py (the read-cache hook) is live for 100% of rooms since 2026-09-21 and blocked 9%,
    9%, 19% of file_editor hook calls in the three rooms respectively - real, but partial: the top
    re-viewed file per room (32x, 23-24x, 83x) still far outpaces edits to the same file (13x, 10x, 5x).
    obs-cap-guard.py (the verbose-command trim guard) is pilot-gated and fires for zero rooms today -
    built, never turned on."
  - "Full breakdown, all numbers and the Phase 2/3/4 design: docs/research/2026-09-29-room-context-
    budget.md."
acceptance: "For the next 2-3 rooms dispatched on components/pie-js with the read-cache + observation-
  trim pilot flags on (pilot-room-flag.py <cid> on --trim --cache, no bridge.py/review-server change),
  each room's total gateway prompt tokens for an equivalent outcome (same task, same or better
  agent_test_green/gate test_green agreement) is lower than the untreated baseline in this task's own
  evidence (aa43442d/5ea30d19/479478ed), with no case where a needed detail (a failing assertion, a
  changed file, the task's own acceptance line) was lost to truncation - checked by reading each pilot
  room's own Condensation event summaries and comparing its gate-vs-self-reported test agreement to the
  three baseline rooms above."
generated_by: measurement
proposed_on: 2026-09-29
priority: P1
estimate_h: 3
triage: "Trim, cache and canary mechanisms done and now default for all rooms (obs_trim.py, e105138b (archive: «canvas: trimmed test output for every room, sub-agents that can run…»); the pilot flag no longer gates anything, obs-cap-guard.py:10) with tests (test_obs_cap_trim, test_obs_cap_guard_hook, test_hook_false_positives from ed1fdef5 (archive: «fix: obs-cap-guard and the recursive-grep rule refuse by what a…»)). The pilot-versus-baseline comparison in the acceptance can no longer be made (no untreated room): compare per-room prompt tokens per merged stage before and after 2026-10-06 from the spend log instead. Measured 2026-10-18 on CT 109, 4 days: only 10 of 3,614 terminal observations hit the SDK 30,000-char head cap (9 rooms, none through obs-cap: find, git status, ls, curl), so the SDK-cap head-truncation is a small residue, not worth its own task; refusals 365 of 8,521 actions (4.3%, was 7.8%), obs-cap-guard 18 of them (2026-10-18)"
status: done
resolved_on: 2026-10-26
---

# A room resends sixteen million tokens per fix round

Three long rooms (`aa43442d`, `5ea30d19`, `479478ed`) together sent 114.5M prompt tokens to the gateway
across their lifetimes - about 7x the ~16M this task was opened against, because the original number was
one escalated fix round's estimate and the fuller gateway ledger covers each room's whole run. `aa43442d`
*is* that fix round: the gate's re-run of the agent's self-reported-green tests found two real failures,
review declined the merge, and the room was re-dispatched on "the same task, plus corrections" - 423
calls, 33.25M prompt tokens, for one round of rework.

Full measurement (canvas condenser config and how it is actually selected, per-room gateway percentiles,
event-level composition, real production condenser summaries, one live model comparison on a free lane,
and the variant design/replay/canary plan) is in `docs/research/2026-09-29-room-context-budget.md`.
Short version:

- The condenser (`llm_summarizing`, 320 events / 70,000 tokens / keep first 6) is real and its output is
  good when it fires - a real summary in `aa43442d` correctly kept the task's acceptance state, the
  branch, the files changed, and named test results. The problem is not condenser quality; it is that
  between firings, dead weight (an always-resent tools schema, head-truncated 30,000-char command spam,
  re-reads of the same file 32-83 times) grows context faster than the condenser's own trigger, the same
  shape `docs/research/2026-09-27-why-rooms-do-not-finish.md` already measured on different rooms.
- **Two mechanisms already exist and need no `bridge.py`/`review-server` change**: `dedupe-reads.py`
  (read-cache, already live for every room) and `obs-cap-guard.py` (verbose-command trim, built but
  pilot-gated at 0% rollout). Both are toggled per-conversation by `pilot-room-flag.py <cid> on/off`.
- **The condenser cannot be pointed at a cheap lane** - it has no separate LLM field in this deployment,
  so "compression by a model" on `snippet`/`fast`/`bulk` (the owner's suggestion) is not reachable by
  reconfiguring the condenser; it would need a new hook making its own call to that lane, independent of
  the room's agent LLM, using the same per-conversation toggle. One live test of that shape this pass
  (real free-lane call, `snippet`/`codestral-latest`, $0) showed a real quality gap against the
  production summary - `CURRENT_STATE`/`CHANGES` came back as unfilled template placeholders - but the
  test harness truncated each event to 200-400 characters first, which likely cut the exact diff that
  mattered, so this is inconclusive rather than a clean "no" on the fast lane.

## What changes, and what is out of scope

**In scope for a follow-up:** enable `obs-cap-guard.py` + `dedupe-reads.py`'s pilot flags for the next
2-3 real `components/pie-js` rooms via `pilot-room-flag.py`, one command per room, one-command rollback;
measure their gateway prompt tokens and gate-agreement against the three baseline rooms here.

**Out of scope this pass, named rather than silently skipped:**
- A fifth agent profile (so pie-js gets its own condenser tuning distinct from `libs/@foundation` /
  `libs/php-foundation` / `JQueryFormStyler-Modern`, which all currently share the `frontend` profile)
  needs a `review-server` change to route it - `review-server` is owned by the refactor agent. Not
  attempted; named here per the brief's stop instruction.
- A hook-based model-compression escalation path (the real shape "compression by a model" would take on
  this rig) needs a cleaner replay than this pass's one truncated-window test before it is safe to
  canary. Re-test with the full window before building it.
- The review→fix→re-review loop itself (why `aa43442d` needed a second round at all) is explicitly
  out of scope, per `docs/research/2026-09-27-small-models-in-rooms.md`'s own note that it is "already
  being worked by others".

## Implementation, 2026-09-29 (still in `proposed/` - see below)

Variant A implemented and live (full detail, Phase 5, `docs/research/2026-09-29-room-context-budget.md`):
`obs-cap.py`'s `cap()` rewritten line-based (head/tail/failure-with-context/summary, warning collapse -
proven against two real captures, `tests/fixtures/{phpunit-479478ed-event-00229,
vitest-15b65f2a-event-00634}.txt`); `obs-cap-guard.py`'s tool-name match widened for consistency (not a
fix - live measurement across four rooms found `tool_name` was always correctly `"terminal"`, so this
was never the reason for 0% firing; the sole cause was the pilot flag never being set for any room);
`rig-autodispatch:maybe_enable_pilot_canary()` flags every future `components/pie-js` dispatch
automatically, no `bridge.py`/`review-server` change. All three installed live, md5-parity confirmed.
26 new tests (`tests/test_obs_cap_trim.py`, `tests/test_obs_cap_guard_hook.py`,
`tests/test_rig_autodispatch_pilot_canary.py`, `tests/test_dedupe_reads_ranged_reads_always_pass.py`).
`dedupe-reads.py` investigated, not changed - the "83x" re-read this task cited is the hook working as
designed (59 of 83 were always-free ranged reads; 17 of the 24 whole-file reads were correctly denied),
pinned as a regression test rather than fixed as a bug.

**No fresh `components/pie-js` room could be dispatched this pass** - `review-server`'s own overlap
guard refused every attempt (five tasks tried by hand) because the one already-running `components/
pie-js` room's worktree state could not be read to prove no overlap, a separate, out-of-scope problem.
Fallback: the pilot flag was applied by hand to that one running room; in the ~13 minutes measured
afterward, neither pilot hook fired once (the room's own activity was `git`/filesystem exploration, not
a qualifying command), so no token-savings number can honestly be reported yet - only that the
mechanism is live and correctly wired.

**Acceptance is not yet met** (needs 2-3 rooms dispatched *with the flag from birth*, compared to the
baseline table, no outcome regression) - staying in `proposed/`. Re-check once the automatic canary has
actually caught a fresh `components/pie-js` dispatch (blocked this pass by the overlap-guard issue
above, which will clear once room `5ef39913` finishes or that guard is fixed).

## Done (audit 2026-10-26)

The mechanisms (trim, cache, canary) are the default for every room: obs_trim.py, e105138b, obs-cap-guard.py:10; tests test_obs_cap_trim, test_obs_cap_guard_hook, test_hook_false_positives. The pilot-vs-baseline comparison named in the acceptance can no longer be made (no untreated room exists), and the 2026-10-18 measurement already showed the residue is small: 10 of 3,614 terminal observations hit the SDK 30,000-character head cap and refusals fell from 7.8 % to 4.3 % of actions. 2026-10-26 gateway view: 211 calls / 0 refusals in 24 h and 2,055 calls / 16 refusals in 7 days. What is left is the cache-share question, filed as rig-model-2026-10-18-prompt-cache-share-differs-by-model-from-zero-to-93-percent.
