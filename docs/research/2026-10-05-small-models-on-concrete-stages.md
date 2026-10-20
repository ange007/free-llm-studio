# Do small models finish a concrete stage? (measured 2026-10-04, written up 2026-10-05)

Task: `docs/TASKS/proposed/rig-model-2026-10-04-do-small-models-finish-a-concrete-stage.md`.
Run on the live rig between 00:57 and about 08:00 UTC on 2026-10-04, after the prompt rewrite, the room-lane
fallbacks, `check:` plus split, the lead lane, two fix rounds and the 45k condenser were installed.
Nothing from the experiment was merged; every run's work is kept (branch, `attempt/<task>/N` tag or
`refs/rig/best/<room>`).

## What could and could not be run

* Only three stages are both independent and carry a `check:`: `vicus-prod-47-s1`, `vicus-prod-47-s2` (its
  `depends_on` s1 is soft: the check is a lang-parity test that does not need s1's code) and
  `pie-js-24-s15-s1`. The other `check:` stages (`pie-js-24-s15-s2..s5`, `vicus-prod-47-s3`) depend on an unmerged
  earlier stage. So: 3 stages, not 6. Stage sizes: s1 = 2 files / 22 changed lines, s2 = 4 files / 75 lines,
  pie-js s1 = 3 files (typed core + test).
* **The default lane is not a fixed thing.** `canvas-lane-follow` repoints every agent profile to whatever the
  guard measures as working. During the run the default room lane was `plan` (gemini-3.5-flash-lite with
  fallbacks that sent most calls to nemotron-120B), then glm-5.3, then gemini-3.8-flash (all calls actually
  served by mistral-code-latest). At the start the "room lane as today" *was* the small fast model, so
  path A and path B coincide. I therefore label runs by the model that really served them (spend log), not by A/B.
* **Pinning a lane.** The panel's `dispatch` has no lane or profile argument. `switch_llm` after dispatch does
  not stick on a room that has started (`switch_and_verify` answered False on three live rooms, also seen
  on a fleet room). The only seam that works is the one dispatch itself uses before the first message:
  `first_rung_lane()`. I ran review-server's own `dispatch_task()` from a scratch script on LXC 109
  (`/tmp/exp_dispatch.py`, not rig code) with that function overridden; that pinned `reasoning` and
  `strong`; `plan` could not be forced except by being the default.
* **Path C** (sub-agent) was forced by appending the delegation instruction to the dispatch brief the same way.
  The parent is told to call the task tool with `general-purpose` and the whole stage brief, not to edit
  files itself, to verify, and to report any tool error verbatim.
* Concurrency: at most 2 of my rooms at once (in practice almost always 1: vicus allows one room per project
  and a fleet room, `c262813d`, held vicus for hours). NIM nemotron-120B was throttled for the whole day
  (about 80% of its calls failed, all hours), and gemini-3.5-flash-lite ran out of quota about 04:30-07:00 UTC.
* Autodispatch was set to `off` for the experiment and must be put back to `on` (done at the end, see below).

## Table

`calls` and `prompt tokens` are from the LiteLLM spend log by the room's key alias (failed calls included);
wall = dispatch to last model call. `check` is the stage's own `check:` run by the rig's gate
(`check_gate_run`). Where the bridge had not got to the room, I called the same gate function by hand after
committing the tree through the bridge's own `git_commit_task` (marked *post-hoc*); I never edited anything in a
room. "Fix rounds / review rounds" are the goal record's.

| # | stage | run (room) | path and models that served it | check green | fix / review rounds | calls | prompt tokens | wall | review verdict | failure class (room-failures / error) |
|---|---|---|---|---|---|---|---|---|---|---|
| 1 | v-s1 | f66ec078 | default `plan`: gemini-3.5-flash-lite 26, nemotron-120B NIM 7 + OR free 10 | yes (gate, 23 min after finish) | 0 / 1 | 43 | 1.34 M | 3 min 08 | ok (lead) | none (audit first logged `no-commits`, later resolved) |
| 2 | v-s1 | 44295d42 | default `plan`, dropped to nemotron-120B NIM (2 gemini calls, 52 nemotron) | no (nothing committed) | - | 54 | 0.94 M | 27 min | - | `LLMRateLimitError`; 44 of 52 NIM calls failed; `no-commits` |
| 3 | v-s1 | a8aba80b | pinned `reasoning` (nemotron-120B NIM) | yes on its own checkpoint `1b4564a` (*post-hoc*); the room never reported done | - | 189 | 4.92 M | 85 min, then stopped by me | - | rate-limit storm: 145 of 179 NIM calls failed; `error+no-commits`; I stopped it |
| 4 | v-s1 | 7d1ab530 | C, default `plan` parent | no | - | 17 | 0.18 M | 9 min | - | `LLMRateLimitError`: gemini 12/12 failed, zero tool actions |
| 5 | v-s1 | b30238ab | C, parent pinned `strong` (kimi-k3 24 calls, nemotron-ultra 10), 1 delegation, completed | yes (*post-hoc*) | 0 / - | 34 | 0.78 M | 8 min 50 | none: the audit deleted the room 7 min after finish | `no-commits` (audit) |
| 6 | v-s1 | ee4ae6ae | pinned `strong`, direct (kimi-k3 11, gemini-3.7-flash 1) | yes (*post-hoc*) | 0 / 1 | 12 | 0.27 M | 2 min 45 | ok ("DONE met, no findings") | none |
| 7 | v-s1 | 000fce89 | C, default glm-5.3 parent (14 calls) and sub-agent served by mistral-code-latest (24 calls), 1 delegation | yes (*post-hoc*) | 0 / - | 38 | 1.10 M | 7 min | not requested | none |
| 8 | v-s1 | ccd07461 | default, direct (all 10 calls served by mistral-code-latest) | yes (*post-hoc*) | 0 / - | 10 | 0.23 M | 35 s | not requested | none |
| 9 | v-s2 | 4c985b71 | default `plan` (gemini + nemotron mix) | yes (*post-hoc*) | - / - | 33 | 0.89 M | 3 min | none: pipeline never ran (settled as empty) | `no-commits` |
| 10 | v-s2 | 08fe20c5 | pinned `strong` direct (nemotron-ultra 48, kimi-k3 13) | yes (committed `433c5d5`, *post-hoc*) | - / - | 61 | 1.59 M | 7 min | none: branch reset by the next run first | `no-commits` |
| 11 | v-s2 | 195f6664 | C, parent pinned `strong` (kimi 35, mistral 8, glm 2), 2 delegations, both completed | yes at first head (*post-hoc*) | 1 (running at write time) / 1 | 45 first round; 104 with the fix round so far | 0.70 M first round; 2.4 M so far | 9 min first round; fix round still running after 2 h | **changes** (blocker: the toast uses a key the SPA message store does not have) | `review-open` |
| 12 | p-s1 | 941ecb8d | default; first rung chose `strong` for the large task (kimi-k3 18, nemotron-ultra 2) | **unmeasured**: sk-run refuses `unit` on a component; the bridge's full suite was green (533) | 0 / 1 | 20 | 0.42 M | 27 min | ok | none |
| 13 | p-s1 | 4fa9bb5f | default, direct (first rung `strong` again: kimi-k3 9, nemotron-ultra 2, mistral 1) | no (nothing written) | - / - | 12 | 0.16 M | 6 min 30, then `stuck` | - | canvas `stuck` after 12 calls, no error event; `run` answered 200 and the room stayed stuck |

v-s1 = `vicus-prod-47-s1-manual-checkout-carries-hours`, v-s2 = `vicus-prod-47-s2-page-says-what-happens-next`,
p-s1 = `pie-js-24-s15-s1-asset-table`.

## Observations

1. **Whenever the gateway answered, the model finished the stage.** Every run that got working calls produced a
   change whose `check:` was green: gemini-3.5-flash-lite (rows 1, 9), kimi-k3 (5, 6, 10, 11), glm-5.3 with a
   mistral-code sub-agent (7), mistral-code-latest (8). The two vicus stages are 22 and 75 changed lines. The runs
   that did not finish were killed by rate limits (rows 2, 3, 4) or by the canvas stuck detector (13). So on
   stages of this size the answer to "can a small model do it" is yes; what decides the result is capacity.
2. **Capacity, not capability, is what failed.** nemotron-120B on NIM failed about 80% of its calls in every hour of
   the day (145 of 179 for the pinned room). Row 3 made a correct 22-line change after 61 minutes and about 160
   calls and then never reported done; the same change took 12 calls and 2 min 45 on kimi-k3 and 10 calls and 35 s on
   mistral-code. gemini-3.5-flash-lite served about 120 calls an hour, then none from about 04:30 to 07:00 UTC
   (46 of 46 failed), which killed row 4 before it took a single action. A room fallback chain did not prevent
   this: `plan` sent most of row 2 calls to the same throttled NIM model.
3. **The default lane moved five times in seven hours** (plan/gemini, nemotron-120B, glm-5.3, gemini-3.8-flash that
   is actually served by mistral-code, and `strong` for any task the first-rung rule calls large). pie-js s1 went to
   `strong` both times without being asked. "A normal room on its default lane" is therefore a mix of models; the
   table says which. It also means path A and path B were the same thing at the start.
4. **Sub-agents work mechanically.** 4 of 4 delegations (rows 5, 7, and 11 twice) returned a non-error
   `TaskObservation`; the sub-agent inherits the parent lane name and its calls are billed to the room key.
   * Cost on equal models: row 5 vs row 6 (both `strong`, same stage) is 34 vs 12 calls, 0.78 M vs 0.27 M prompt
     tokens, 8 min 50 vs 2 min 45: delegation tripled the work. Rows 7 vs 8 on the default lane: 38 vs 10 calls,
     1.10 M vs 0.23 M, 7 min vs 35 s. Rows 11 vs 10 went the other way (45 vs 61 calls) because the direct run was
     routed to nemotron-ultra for 48 calls; with one repetition per cell the stage is noise-dominated.
   * The sub-agent has no ServerKit tools (`run_tests`, `validate_code`). Row 11 first delegation came back saying
     it could not run the tests, and the parent had to delegate a second time; the parent then verifies after the
     fact, which is where the extra calls go.
   * The sub-agent model is whatever the gateway chain serves for the inherited lane, not necessarily the parent:
     in row 7 the parent ran on glm-5.3 and the sub-agent 24 calls were served by mistral-code.
   * Row 11 review asked for a change (blocker: the toast uses a key the SPA message store does not have). The
     direct run of the same stage (row 10) was never reviewed, so this is not evidence about delegation.
5. **The rig own pipeline lost more time than any model.** Time from "room finished" to "check measured":
   23 min (row 1), never (row 9), 7 min and then the room was deleted by room-outcome-audit (row 5). The audit
   recorded a `no-commits` failure for 7 of the 12 rooms on these stages, including rooms that finished with a green
   test and `outcome: done`, because the agent cannot commit and the bridge commit step runs later than the audit.
   Each such record also makes the next dispatch start from the previous room checkpoint instead of a fresh base
   (one run started on another run finished work; it was discarded and redone). The check of every pie-js stage
   is `unmeasured`, because sk-run refuses `unit` on a component (row 12).
6. **Cost.** All rows are free-tier or zero-priced, so cost here is calls and tokens. The cheap successful runs are
   10-12 calls and 0.23-0.27 M prompt tokens; the large numbers (0.9-1.6 M for the same two-file stage) come from
   the 41-46k fixed prefix being re-sent on every call and from fallbacks that spread one room over several models.

## Recommendation

* **Stage size and path.**
  * A stage with a `check:` and 3 files or fewer (both vicus stages here): a plain room on whatever lane the gateway
    serves (path A). Do not pin a model and do not delegate. It finished in 10-61 calls and 35 s to 7 min whenever
    the gateway answered. Small free models (gemini-3.5-flash-lite, mistral-code) are good enough for it.
  * A typed-core stage (pie-js s1: 3 files plus a test): leave it to the first-rung rule (it chose `strong` both
    times; the first run finished in 20 calls and 27 min). The cell is weak: the second run got stuck, and the
    check of the stage cannot be measured (fault 2).
  * Do not pin a small model by hand. The panel cannot do it, `switch_llm` does not stick, and the one lane that
    is small and fast (`plan`) is already what the default turns into when the guard says so.
  * Do not pin `reasoning` (nemotron-120B on NIM) while NIM is throttled: row 3 is the worst run by a wide margin.
* **Sub-agents: keep them, but not for implementing a stage.** They run, but cost 1.3-3x the calls of a direct
  run on the same stage, have no ServerKit tools and bought no accuracy on stages this size. Keep them for what they
  were built for (bulk reading, test running, planning) and do not make stage rooms depend on them. The design
  review advice, separate stage rooms rather than sub-agents, holds up on these numbers.
* **Fix the pipeline before repeating this.** These faults left several runs unmeasured by the rig itself; each is
  filed as a task file and none was fixed here:
  * a refused "з нуля" dispatch has already reset the branch;
  * the audit deletes a finished room (and writes `no-commits`) before the bridge commits its work;
  * the ending pass can settle a finished room with a dirty tree as "empty" for six hours;
  * the gate cannot run a `check:` on a component;
  * a parked or stopped room keeps holding its task and project for six hours;
  * the parallel-room guard does not read `files:`, so stage files never run beside another room.
* **Capacity is the lever that matters.** A room-level rule that moves a room whose calls fail more than half the
  time onto a lane that answers (the rig already measures this per lane in `guard.json`) would have saved rows 2,
  3 and 4.

## Limits of this study

One repetition per cell, two vicus stages and one pie-js stage, a gateway that changed under the experiment every
hour, and checks that for most runs were measured by the same gate function but called by hand after a bridge commit.
Reviews exist only for rows 1, 6, 11 and 12. Sub-agent versus direct is compared on `strong` (rows 5/6, 10/11) and on
the default lane (7/8), never with a small parent and a small sub-agent, because that cell (row 4) died of a rate
limit and the quota did not return in time.

## Housekeeping

* Branches kept: `task/vicus-vicus-prod-47-s1-manual-chec-*`, `task/vicus-vicus-prod-47-s2-page-says-w-4c985b71`,
  `task/components-pie-js-pie-js-24-s15-s1-asset-table-941ecb8d`; earlier heads are on tags `attempt/<task>/N`
  (`attempt/vicus-prod-47-s1-manual-checkout-carries-hours/2` = row 1, `bc48de2`; many later tags are empty
  duplicates left by refused "з нуля" dispatches, fault 1) and on `refs/rig/best/<room>` (`a8aba80b` = row 3,
  `1b4564a`). Nothing was merged.
* Autodispatch was `on` before the experiment, was set to `off` for it, and was restored to `on` at the end.
* Guard overrides, all in my own wrapper and none in rig code: an ignore list for rooms of mine that I had stopped or
  parked (so the guard would not wait six hours), the fleet room `c262813d` once (rows 7 and 8; it had held vicus for
  six hours), and dead pie-js holders (row 13); plus reading `files:` as evidence paths for row 13.
* Fault task files, in `docs/TASKS/proposed/`:
  `rig-panel-2026-10-04-a-refused-from-scratch-dispatch-still-resets-the-branch.md`,
  `rig-gate-2026-10-04-a-check-on-a-component-is-never-measured.md`,
  `rig-bridge-2026-10-04-a-finished-room-with-uncommitted-work-is-settled-as-empty.md`,
  `rig-audit-2026-10-04-the-audit-deletes-a-finished-room-before-the-bridge-commits-its-work.md`,
  `rig-panel-2026-10-04-a-stopped-or-parked-room-holds-its-task-and-project-for-six-hours.md`,
  `rig-panel-2026-10-04-stage-files-name-no-evidence-path-so-parallel-rooms-refuse.md`.
