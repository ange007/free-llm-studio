---
id: rig-model-2026-09-30-paid-money-is-spent-only-by-an-explicit-last-rung
project: free-llm
source: owner
severity: important
evidence:
  - "Owner, 2026-09-30: the planner may decide we have no free models (they exist but are not set up) and burn
    the paid credit before the free models even start to struggle."
  - "Owner, same day, on the design: mark certain providers as 'last-chance' and build a queue from them;
    other paid providers (like OpenCode) keep being used for planning, review etc. where they fit better, as
    long as they are not marked last-chance."
  - "It already happened once: overseer-opus-2026-09-13-the-weekly-replan-ran-on-a-post-reboot-view-and-pinned-
    two-lanes-to-a-paid-provider. openrouter-watch only caps money ($0.30/day, $1 floor); nothing stops a paid
    deployment from entering a lane it should not."
acceptance: "(1) a per-provider role in the policy and on the panel card: `last_chance: true` plus an order
  number; last-chance providers form one ordered queue (lane `last-chance` with -fbN in that order), built by
  model-plan from their tool-capable models; (2) a last-chance provider never appears in any other lane: checked
  on every `model-plan --apply --write` (a violation refuses the write) and by a timer (removes the entries and
  raises one warn notice); (3) the `last-chance` lane is requested only by the s3 ladder for one room, after its
  free rungs failed (recorded in model_switches); any other call through it is refused by a gateway callback or
  key scope, and logged; (4) paid providers WITHOUT the flag (OpenCode today) keep their current use: model-plan
  may place them on plan/review/etc. where they score best, under their own purse and daily limits - this task
  does not restrict them; (5) the planner never moves traffic to any paid provider because free capacity looks
  exhausted or unknown: a lane with no free head raises 'no free model for lane X: check the catalogue/probe';
  (6) the panel shows spend per room and per last-chance provider, and the rung that caused it; (7) tests: an
  empty free catalogue -> alert and no last-chance entry anywhere; a free-lane request never reaches a
  last-chance deployment; the queue follows the configured order."
generated_by: owner
proposed_on: 2026-09-30
---

# Paid money is spent only by an explicit last rung

Two kinds of paid provider. A subscription like OpenCode is a normal lane member where it is the best choice.
A pay-as-you-go account marked last-chance (OpenRouter credit, for instance) is a queue that only a room which
has already failed on free models can reach, never a planner that misread the free supply.

## Outcome (2026-09-30)

Built and tested on the worktree branch `worktree-agent-adbc2f07a3e7eb19f` (commit `012a81b` (archive: «feat: pay-as-you-go money is spent only by an explicit last rung») the change, then
its two install scripts and this file). **Not installed on any host and not pushed**: the live gateway, panel
and rooms are untouched; the operator's steps are printed at the end of each install script and listed below.

What each acceptance item became:

1. **Card fields.** `last_chance` (a switch) and a place in the queue (1-99) on the provider card. They go in the
   same request as `paid` and the limits (`provider_request` -> `provider-apply.set_last_chance`), which writes
   the policy's `last_chance: {basket: place}` block (an off entry stays as `false`, comments kept) and answers
   `last chance: ON for openrouter-free, place 2 in the queue`; the card's status line shows that sentence next
   to the route result, and a line on the card shows the standing.
2. **Queue.** `model-plan` builds the lane `last-chance` (+ `-fbN`) from the marked providers' tool-capable
   models, provider by provider in the configured order (none of the reorder passes is applied, so nothing can
   shuffle it), at the 70000-token request size and inside each provider's request caps; up to 3 per provider.
   It is never probed (a probe of a pay-as-you-go model is a purchase). It follows the provider's `paid:`
   switch, so when `openrouter-watch` switches the priced band off at its daily cap the queue keeps the free
   band only.
3. **Invariant.** A marked provider appears in no other lane: pools are split before planning, pins that would
   break it are refused, and the file about to be written is checked (`--apply --write` refuses with a notice;
   a hand-written alias or a lane left alone is taken out with a line saying so). `last-chance-scrub`
   (+ `.service`, `.timer`, every 10 min) removes any entry that got in another way, renumbers the lane,
   reloads litellm and raises ONE warn notice through `rig-notify`.
4. **Ladder rung.** `common/ladder.py` + `lanes.py`: the last rung is `last-chance` when the gateway lists it,
   else `plan-paid` as before. It opens only when every free rung failed twice on the record AND the room was
   really moved onto each (`model_switches`); an unusable middle rung can no longer let the walk skip to the
   money. **Gateway enforcement (key scope + callback):** the ladder switches the room onto the key
   `rung-last-chance` (made by `last-chance-key`, own `max_budget`, kept in the canvas profile of that name and
   read back encrypted like a room key); `last_chance_gate.handler`, listed first in the callbacks, admits
   `last-chance` to that key alone and that key to nothing else. Any other caller (room key, the bridge's
   shared key, the master key, no alias) gets a 403 with a sentence, one journal line and one line in
   `/var/lib/litellm/last-chance-refusals.jsonl`. It fails closed for that lane. No key, no switch, no spend.
   A key was chosen over a per-room flag because the ladder runs in the bridge container (no management token)
   and the clean round after a switch runs on the shared key, so a flag on a room key would never be there.
5. **No silent paid fallback.** A lane whose pool has no eligible free model (empty or unread catalogue, probes
   missing) raises `no free model for lane X: check the catalogue/probe`, is not put in the plan (so the write
   leaves its rows as they are), and one warn notice goes out; `--check` exits 1. A catalogue with nothing for
   the ordinary lanes says `no free model for any lane`. `plan-paid` is paid on purpose and exempt.
6. **Spend visibility.** `usage.json` gains `last_chance` (queue, day and week spend per room and provider with
   the rung, additive). The room row on `/dash` gets a line (`last chance: $ - calls - rung - provider`), the
   provider card gets the day/week money and the rooms with their rung. The rung rides on the spend row as
   `spend_logs_metadata.rung` (`code>strong>last-chance`).
7. **Tests.** `tests/test_last_chance.py` (25: queue order, request caps, paid switch, empty free catalogue ->
   alert and nothing moved, a free-lane request never reaches a queue deployment, write refusal, scrub, gate,
   OpenCode still placed on a paid tier), `tests/test_last_chance_ladder.py` (24: ladder picks the queue only
   after the free rungs, key and header on the switch, card request, policy edit, key script),
   `tests/test_last_chance_patch.py` (6), `tests/tier3/test_last_chance_card_rendering.py` (8). Against the
   code before the change 30 of the 48 in the first two files fail. Slot `last-chance` on LXC 109: tier 1 1693
   passed / 4 skipped, tier 2 32 passed, tier 3 64 passed / 2 skipped, node 28 passed.

OpenCode is unchanged: still a normal lane member under its purse; the only new rule that touches it is item 5
(it may lead a lane it beats a free candidate on, never because no free candidate exists).

**Consequence to know before the owner ticks OpenRouter:** the provider leaves EVERY other lane, its `:free`
band included; only the queue serves it. `tests/test_worker_ladder.py`'s patch-script test now compares with
the files as they were when that script shipped (`94edcc0` (archive: «fix: hook name does not collide with handover.clean_round; s3 patch…»)) instead of the working tree, so a later edit of
model-plan is not that script's failure.

Install (in this order; the scripts print the commands too):
- gateway 104: `python3 rig/.paid-money-is-spent-only-by-an-explicit-last-rung-gateway.py`, then
  `install -d /var/lib/litellm`, `systemctl daemon-reload && systemctl enable --now last-chance-scrub.timer`,
  `model-plan --verify`, `model-plan --apply`, `model-plan --apply --write`, `last-chance-scrub --check`.
- devtools 109 (after this is on origin/main): `devtools-stacks/rig-core/install --ref <sha>`, then
  `python3 rig/.paid-money-is-spent-only-by-an-explicit-last-rung-devtools.py`, `systemctl restart review-server`,
  `last-chance-key --usd-day 1.0`, `last-chance-key --check`, `rig/panel-smoke`.
