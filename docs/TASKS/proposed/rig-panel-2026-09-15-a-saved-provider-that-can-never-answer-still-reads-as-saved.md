---
id: rig-panel-2026-09-15-a-saved-provider-that-can-never-answer-still-reads-as-saved
project: free-llm-studio
source: owner-request
severity: minor
evidence:
  - "The owner's own report, 2026-09-15, pasting the card's output verbatim: one `✓ github_copilot: ...`
    line followed by two bare `✗ github_copilot:` lines, and the question «Я вже декілька разів нажимав
    \"зберегти\" (але ж там \"таймер\")» - reading three results as three presses of one button, and
    suspecting the file-relay timer of eating them."
  - "The three results are not three presses and not one action. Read from the mirror
    (`devtools-stacks/litellm/requests/`): `github_copilot-1789397319.result.json` and
    `-1789397401.result.json` are both `\"action\": \"signin_start\"`, `\"ok\": false`, written
    **2026-09-14 17:50** - yesterday, and from the *sign-in* button, not Save. `-1789487172.result.json`
    is `\"action\": \"apply\"`, `\"ok\": true`, written **2026-09-15 18:46**. Save worked, first press,
    and the card renders a day-old failure of a different button beside it as if both were current."
  - "The failure those two carry is already fixed and live. Their error is `copilot-signin`'s own usage
    string - `usage: copilot-signin start|status|forget <github_copilot|chatgpt>` - i.e. the tool was
    invoked with no subcommand. `rig-run`'s own comment names it (`devtools-stacks/litellm/rig-run:86`:
    'but copilot-login -> login, and copilot-signin only knows `start`. Named explicitly instead') and
    line 89 carries the fix, `copilot-login) action=\"start\" ;;`, shipped in `62254c5` (archive) ('two real bugs
    caught by the owner actually trying it, both live-verified fixed'). Verified live on the gateway
    2026-09-15: `md5sum /usr/local/bin/rig-run` = `60331aea6454d95417f92b023a281100`, byte-identical to
    the repo copy, and the fixed line is present. The sign-in has simply not been retried since."
  - "Meanwhile the successful apply states plainly, in its own `did` list, that the provider cannot route:
    `no key given and none present - the provider stays unconfigured`, and `discovery: github_copilot --
    class \\`subscription\\` is not discoverable - its models are named by hand`, with `\"plan\": []`.
    Confirmed against the live gateway: `grep -c github_copilot /etc/litellm/config.yaml` returns **0**,
    while `/etc/litellm/providers.yaml` carries it in three places (line 10 in the provider list, line 88
    `github_copilot: false` under `paid:`, line 474 among the free-tier entries). Three policy toggles,
    zero routes."
acceptance: "A provider card states what is actually true about that provider right now, assembled from
  live state rather than from a pile of past result files: whether it holds a credential, whether any
  model of its is deployed into the router, and - for a `subscription`-class provider whose models can
  never be discovered automatically - that naming its models by hand is a required remaining step, not an
  optional one. A result from a previous day, or from a different button, is either not shown on the card
  at all or is visibly dated and labelled with the action it belongs to. Proven by pressing Save on
  `github_copilot` and seeing one current result, then pressing sign-in and seeing the device code the
  now-fixed path returns."
generated_by: owner-request
proposed_on: 2026-09-15
priority: P2
estimate_h: 1
triage: "narrowed: results need a date and an action label (providers.html:1190-1194 prints last 6 results with neither; lastLine :860) (2026-10-13)"
---

# Three results, two buttons, two days - rendered as one answer

The owner pressed Save once and read the card as having failed twice. Every individual fact on that card
was true; the assembly was not. Two of the three lines were yesterday's sign-in attempts, failing on a bug
that has since been fixed and deployed, and nothing on the card said either thing - not the date, not
which button they came from.

Underneath the display problem sits a substantive one worth stating separately, because fixing the
rendering would otherwise hide it: `github_copilot` is switched on in three places in the policy and
cannot answer a single request. It has no credential (the sign-in never completed), and even with one it
would have no routes, because a `subscription`-class provider's models are not discoverable and nobody
has named them by hand. The apply result says all of this, accurately, in prose the card does not
surface - so the provider reads as "saved and enabled" while being, in every operational sense, off.

## Triage note (2026-10-13)

Scope narrowed by the verifier (2026-10-13): provider_state now states credential, routes and reason, so those acceptance items are met. Open: 'a result from another day or another button is not shown, or is dated and labelled with its action' - providers.html:1190-1194 still prints the last 6 results with no date and no action, and `lastLine` (:860) has neither.
