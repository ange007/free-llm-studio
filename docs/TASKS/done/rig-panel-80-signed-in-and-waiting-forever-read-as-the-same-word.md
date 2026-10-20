---
id: rig-panel-80-signed-in-and-waiting-forever-read-as-the-same-word
project: free-llm
source: owner-report
severity: minor
evidence:
  - "The owner's report: the Providers page shows GitHub Copilot stuck in a permanent `waiting`/`чекаю`
    state. Live on the gateway (104, `copilot-signin status github_copilot`): `{\"state\": \"signed-in\",
    \"account\": \"ange007\", \"age_s\": 81517}` - about 22.6 hours old, no `pending.json` on disk, `
    last.json` says `signed-in`. The device-code flow itself is not stuck and never was; the sign-in
    completed the same session it was started (`poll.log`: `19:51:24 device code requested` →
    `19:51:48 _poll: finished, state=signed-in`, 24 seconds, 2026-09-14)."
  - "`config.yaml` on the gateway has zero `github_copilot/` model entries (`grep -i copilot
    /etc/litellm/config.yaml` → no match), and the registry's own record confirms it:
    `providers-registry.json`'s `github_copilot` entry carries `\"installed\": false`. `usage.json` has no
    allowance rows for the `github_copilot` basket, so `calls` is not merely low, it is structurally zero -
    nothing in the gateway's config can ever route a request there."
  - "`provider-state`'s own docstring names the design: `waiting` is 'the honest state for the key is in
    and nothing has used it yet - which is most of the first hour of a new provider's life'. That is true
    for a provider the catalogue already knows about. `providers-state.json` measured before this fix:
    `\"in_catalogue\": 0, \"calls\": 0, ..., \"note\": \"signed in as ange007; nothing has routed here
    yet\", \"state\": \"waiting\"` - the same sentence a lane one probe away from `working` would show,
    on a lane that structurally cannot receive a probe because nothing has ever registered it into the
    model list. Two different waits, one bounded (an hour) and one open-ended (until a human presses
    Save), collapsed into the same word and the same note text."
  - "The collapsing happens in two places that both compute `state` the same way and neither consulted
    `in_catalogue`: `provider-state:449-451` (writes `providers-state.json`, the file every fallback and
    every `note` field ultimately traces back to) and `review-server:4524-4530` (the live `rig-api` path,
    which recomputes `state` from a fresh `copilot-signin status` call and used to leave `row.note`
    exactly as stale as whatever `providers-state.json` last carried - up to the relay's own ~2 minute
    lag - even though `row.state` itself was fresh)."
  - "The top-level pill a reader sees before opening the card (`panel.js`'s `providerPill`, `STATE_LOOK`
    → `.pill.wait`, text `t(\"state_waiting\")` = `чекає`/`waiting`) carried
    no `title` and no other differentiator - a reader who has not expanded the card cannot tell a genuine
    fifteen-minute device-code wait from a lane that will sit there until somebody acts. The detail card's
    own `signinBlock` already reads `row.signin.state` directly and correctly shows a `signed in` pill
    with the account name once expanded, which is what makes the collapsed `waiting` pill read as a
    contradiction (`waiting` on top, `signed in as ange007` one click down) rather than as a stuck flow."
acceptance: "The `waiting` state for a signed-in, zero-traffic connected-account provider says, in its
  `note` (and now in the top pill's own `title`), whether the wait is bounded (the provider is in the
  catalogue, first-hour probing applies) or open-ended (`in_catalogue: 0`, nothing will route until the
  provider is registered - 'press Save to route it'). Verified live on both hosts after deploying: the
  gateway's `providers-state.json` for `github_copilot` now reads `\"note\": \"signed in as ange007; not
  yet added to the model list - press Save to route it\"` with `state` still honestly `waiting` (it truly
  cannot route yet - this is not the bug); the panel's own `/api/dash/providers` answers the identical
  sentence through the live `rig-api` path (`signin_via: \"rig-api\"`), confirming the fix applies to the
  fast path and not only the up-to-2-minute-stale mirrored file."
generated_by: claude-sonnet-5
---

# Signed in and waiting forever read as the same word

## What "waiting" actually meant

Three things could produce a permanent `waiting`/`чекає` on the Copilot card, and
the owner's report named all of the plausible ones: a device code genuinely still pending, a stale pending
state nobody cleared, or the flow having completed while the UI never caught up. None of those was it.

Live on the gateway (104, `root@192.168.1.162`): `copilot-signin status github_copilot` answers
`{"state": "signed-in", "account": "ange007", "age_s": 81517}` - signed in about 22.6 hours before this
was investigated, `pending.json` does not exist, `last.json` says `signed-in`. `rig-api`'s own log shows
nothing but `status github_copilot -> signed-in` on a loop. The device-code flow itself worked, finished in
24 seconds the evening before (`poll.log`), and has not needed to run since.

What actually is permanent: `providers-registry.json` carries `"installed": false` for `github_copilot`,
`config.yaml` has zero `github_copilot/` model entries, and `usage.json` has zero allowance rows for that
basket. This is not "hasn't gotten traffic yet" in the sense the code assumes - it is "cannot structurally
get traffic", because nothing in the gateway's routing config names a Copilot model to send a request to.
Signing in and registering a provider into the model list are two separate steps (`copilot-signin start`
vs. `provider-apply`'s `register`/`enable`/`discover`, reachable from the same card's "Save" button), and
only the first one has happened for this account.

## Why the word lied

`provider-state`'s own docstring is explicit about the intended meaning: `waiting` is "the key is in and
nothing has used it yet - which is most of the first hour of a new provider's life." That description is
accurate for a provider already in the catalogue (`in_catalogue > 0`) sitting between being wired up and
its first probe. It is not accurate for `in_catalogue: 0`, where there is no mechanism that will ever move
the state on its own - no probe, no traffic, nothing. Both `provider-state` (which writes the canonical
`providers-state.json`) and `review-server`'s live `rig-api` path (which recomputes the same mapping for
speed, bypassing the ~2 minute relay mirror) computed `state == "waiting"` from `signin_state == "working"
and not calls` alone, without ever looking at the `in_catalogue` count both of them already had in hand.

The collapsed card's pill made this worse, not better: a reader sees `waiting` with no further information
until they expand the card, at which point the detail block (`signinBlock`, which reads `row.signin.state`
directly) correctly says `signed in as ange007` - a plain contradiction between the summary and the detail
that reads exactly like a stuck flow, even though nothing is stuck.

## The fix

Both places that compute the `working → waiting` transition for a connected-account provider now
branch on `in_catalogue` (already computed in both files, just unused for this decision) rather than
writing the same sentence either way:

- `devtools-stacks/litellm/provider-state`: `note` now reads `"; nothing has routed here yet"` only when
  `counts.get(basket, 0)` is non-zero (the bounded, first-hour case); otherwise `"; not yet added to the
  model list - press Save to route it"`.
- `devtools-stacks/host-scripts/review-server`: the live `rig-api` path (`fresh` override block) now
  writes the same distinction directly into `row["note"]` instead of leaving it as whatever the
  potentially-stale mirrored file last said, using `row["in_catalogue"]` which was already assembled a few
  lines earlier in the same function.
- `devtools-stacks/review-panel/panel.js`: `providerPill` now puts `row.note` in the pill's own `title`
  attribute when present, so the distinction is visible on hover without expanding the card - the
  collapsed view is where the report came from, and that is where the answer should be too.

Deliberately not done in this pass: registering `github_copilot` into the model catalogue myself (the
"Save" button's own `register`/`enable`/`discover` path) or running `model-plan --apply --write` to
actually install it into `config.yaml`. Both are real, available next steps - and the second one changes
live routing/fallback chains rig-wide, which is a bigger, more consequential action than a wording fix and
belongs to a deliberate decision, not a side effect of chasing a confusing pill. The note now says exactly
what that next step is ("press Save to route it").

## Verified live

Deployed to both hosts following this repo's patch discipline (`.bak-copilot-waiting-note` backup at each
path, mode preserved, `ast.parse`/`node --check` before install):

- `provider-state` on the gateway (104): re-ran it by hand. `providers-state.json`'s `github_copilot` entry
  now reads `"note": "signed in as ange007; not yet added to the model list - press Save to route it"`,
  `"state": "waiting"` (still honestly waiting - it still cannot route, which is real and not the bug).
- `review-server` + `panel.js` on the panel (109), `review-server.service` restarted clean, no errors in
  `journalctl -u review-server`. Queried `/api/dash/providers` directly: the `github_copilot` row answers
  the identical corrected sentence through `signin_via: "rig-api"` (the live path, not the up-to-2-minute
  mirror), confirming the fix reaches the fast path a reader actually sees on a normal page load, not only
  the fallback.

Not exercised this pass: an actual browser render of the pill's new `title` tooltip (the JS syntax was
checked with `node --check` and the logic traced by hand; `mcp__plugin_playwright` tools were not available
in this session to confirm the rendered DOM).

Branch: `fix/copilot-waiting-note` in this worktree.
