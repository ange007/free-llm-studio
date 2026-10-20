# Operator hand-off, 2026-09-30 (weekly limit nearly spent)

Installed and live by the end of 2026-09-30 (rigcore release d30b8769 (archive: «file: s4 outcome written into the done task file») on 109, gateway on 104): merge gate
(blocked / artefact-only), released-worktree git init fix + hook + sweep, fix rounds s1-s4 (worse round reset,
rig-side blockers, model ladder with lane `strong`, clean rounds with a checked handover note), panel provider
fields with live save status, Cloudflare basket (10k neurons/day via GraphQL, fast/bulk tails only),
openrouter-watch reading the :free band from /api/v1/key, outline tool + big-read guard (400 lines) + skill rule.

Not live-proven yet: a real clean round, a real ladder switch to `strong`, a real big-read refusal in a room.
Flaky: tests/test_task_branches.py::test_release_worktree_recovers_a_link_that_does_not_point_back fails in
a full run, passes alone (order-dependent).

Next, in order:
1. Experiment lane `strong` on the gateway (nemotron-ultra-nim, oss-groq, openrouter large :free, cloudflare gpt-oss-120b as last), then switch 3 already-failed tasks to it (`rigcore.lanes.switch_and_verify`) and compare with their weak-lane runs. Decides whether the model or the task shape is the bottleneck.
2. s3 model rotation, s4 clean rounds (same task file, b2d2d7e (archive: «file: a fix round makes the branch worse and nothing notices») / 33e11e6 (archive: «file: the first model rung follows task difficulty (jev-router idea…») / 5f210ec (archive: «file: the handover note is written on a lane with fallbacks, not a…»)).
3. More distinct models on per-model-limit providers and prompt-cache hit rate (0dbcf68 (archive: «file: more capacity from the providers we already have»)).

State today: 14 days = 58 rooms, 35 ended badly; no canvas room merged by itself on 2026-09-30. pie-js s07-s12 landed on `future` (bdbb297) by operator agents. Do not merge pie-js-25 (55e3c847): blocked, artefacts only.

## Priority set by the owner, 2026-10-04

1. Stabilise first: finish and install the work in flight (prefix + skill, check: + split, role/variant lanes), then the
   scout, each after the independent design review (docs/research/2026-10-04-design-review-of-the-next-changes.md).
2. Immediately after stabilisation, before new features: finish the bridge / goal-watch simplification - rig-core steps
   14-20, the rest of step 32 (dash, hostgit), 33-34, and rig-core-2026-09-29-the-orchestrator-is-one-file-named-after-
   a-chat-app (split oh-telegram into orchestrator + Telegram channel). Use the design review answer to question (e)
   to decide what to delete rather than move.
