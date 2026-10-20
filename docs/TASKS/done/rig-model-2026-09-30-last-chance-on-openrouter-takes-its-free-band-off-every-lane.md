---
id: rig-model-2026-09-30-last-chance-on-openrouter-takes-its-free-band-off-every-lane
project: free-llm
source: operator
severity: important
evidence:
  - "The last-chance queue (76be699 (archive: «docs: the last-chance task is done, with its outcome»)) keys the flag by allowance basket. The OpenRouter card maps to
    `openrouter-free`, and the agent's own report says: ticking last chance takes OpenRouter, including its
    :free band, out of every other lane; the status line reads 'last chance: ON for openrouter-free'."
  - "The :free band is 1000 requests a day and heads live lanes: `strong` is led by
    openrouter/nvidia/nemotron-3-super-120b-a12b:free (2026-09-30)."
acceptance: "(1) last chance marks only the PRICED band of a provider that has both (OpenRouter: priced models,
  not `:free` ones); its free band stays in normal lanes; (2) the panel card says which band the flag covers;
  (3) a test: OpenRouter ticked -> no priced OpenRouter model outside `last-chance`, and `:free` models still
  eligible for strong/plan/etc.; (4) until this is live, the owner does not tick last chance on OpenRouter."
generated_by: operator
proposed_on: 2026-09-30
---

# Last chance on OpenRouter takes its free band off every lane

The flag was meant for paid money. On a provider with a free and a priced band it removes both, and the free
band is one of the strongest free supplies we have.

## Outcome (2026-09-30)

Built and tested on worktree branch `worktree-agent-ac7d6480a57825d7e` (commit 833b8fa (archive: «fix: last chance covers a provider's priced band only, its free band…») the change, then the two
install scripts and this file). **Not installed on any host and not pushed.**

The rule: last chance marks only the PRICED band of a provider that also has a free band (an account filed under
`<name>-free` beside `<name>`, today OpenRouter); its `:free` / zero-priced models stay in the normal lanes. A
provider with one band (groq, nim) is still wholly the queue's when marked.

1. **Priced band only.** One rule in `last_chance.py` (`row_is_free`, `entry_is_free`, `_split_account`), used by
   `split_pool` (the planner's pool split) and `_offenders` (the write-time invariant, `last-chance-scrub`). The
   gate only decides by key and lane, so it is unchanged and agrees by construction. `openrouter-watch` still
   switches the priced band off at its money cap through `paid:`; the queue follows it (it then holds nothing).
2. **Card.** The last-chance hint (uk and en) now says only the provider's PRICED models leave every other lane
   and that its free `:free` models stay in the normal lanes.
3. **Tests.** `tests/test_last_chance_band.py`: OpenRouter ticked -> no priced model outside `last-chance` and
   `:free` models placed in ordinary lanes; split_pool / violations / scrub / the timer keep `:free` entries;
   the gate still refuses non-rung keys. Two older tests were updated to the new rule.
4. **Until installed** the owner does not tick last chance on OpenRouter (install scripts in `rig/`:
   `.last-chance-covers-the-priced-band-only-gateway.py`, `...-devtools.py`).
