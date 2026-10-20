---
id: rig-panel-2026-09-15-the-deny-list-does-not-say-what-kind-of-ban-each-row-is
project: free-llm
source: owner-request
severity: minor
depends_on: rig-panel-2026-09-16-the-deny-lists-kind-and-duration-reach-the-card
evidence:
  - "The owner's own reading of the Policy card, 2026-09-15, after being shown the live deny list: «варто
    тоді додати колонку з типом політики напевно» - the conclusion drawn unprompted from seeing rows of
    three unlike kinds sorted together under one heading. His follow-up question on the same card, about
    the `-contributor` row: «Чиє рішення?» - a decision he could not tell was his own from the card, and
    could not revisit from it either."
  - "**Everything but the write path is now done and live** - see
    `docs/TASKS/done/rig-model-2026-09-16-a-ban-that-does-not-say-what-kind-it-is-or-how-long-it-lasts.md`
    (every deny entry carries a `kind` and an honest duration, in the policy) and
    `docs/TASKS/done/rig-panel-2026-09-16-the-deny-lists-kind-and-duration-reach-the-card.md`
    (`/api/dash/policy` forwards `kind`/`until`/`recheck_after`/`recheck`; the card renders a duration
    per kind and flags a `temporal` row past its own `until` or a `structural`/`capability` row past its
    `recheck_after`, never a `policy` row by age; a substring rule now shows every catalogue id it
    matches, not just the first found - `-contributor` names both `muse-spark-1.2-contributor` and
    `muse-spark-1.3-contributor` and the baskets each is served from). This task is narrowed to what is
    left: nothing can be changed from the card."
  - "`/api/dash/policy` is still read-only. `grep` across `devtools-stacks/host-scripts/review-server`
    finds one consumer of the deny data (`drawPolicy()`) and no write path of any kind for `deny` -
    changing or lifting a ban still means hand-editing `/etc/litellm/providers.yaml` on the gateway
    directly, including lifting the owner's own `policy` decisions."
  - "The shape to reuse already exists and is documented in `review-server` itself, in the comment block
    above `RIG_API` (`# ────────────────── the gateway's narrow control API...`): every provider action
    that carries anything sensitive travels as a file written into
    `devtools-stacks/litellm/requests/<id>.json`, carried to the gateway by `provider-request-carry` on
    a ~2 minute timer, applied by `devtools-stacks/litellm/provider-apply`, answered by a
    `<id>.result.json` written back - built so a provider key never sits in clear text in the
    MEGA-synced tree (`[[keys-on-the-mega-mirror]]`). A deny-lift carries no secret, but it is the same
    shape of action - a panel-initiated change to `/etc/litellm/providers.yaml` that only the gateway may
    actually make - and `provider-apply`'s own `policy_write()` door (parse-check, comment-preservation,
    atomic replace, `.bak-<slug>`) is exactly the doorway such a write belongs behind, the same one
    `policy_forget()`/`record_provenance()`/`caps_write()` already use for every other policy edit this
    tool makes."
  - "The gateway-side re-check this pair of tasks already shipped
    (`model-daily-cap --recheck`, on `model-deny-recheck.timer`) is deliberately built so that **nothing
    it does can lift a `structural`, `capability` or unclassified entry, and it never auto-lifts anything
    at all** - it only records what it found. A panel write path is the one new way a human, rather than
    a clock or a probe, could remove a ban - and it must enforce, in the handler that actually writes the
    file, the same restriction the re-check enforces on itself: only `kind: temporal` (its window is over)
    and `kind: policy` (the owner reversing his own earlier decision) may ever be lifted this way. This is
    a structural requirement on the handler, not a UI nicety - the acceptance below asks for the refusal
    to hold even when the write endpoint is called directly, bypassing the button entirely."
acceptance: "A deny-lift action exists on the panel-to-gateway relay: the panel writes a request naming
  the deny key, `provider-request-carry` carries it to the gateway on its existing schedule, and
  `provider-apply` applies it through `policy_write()` the same way every other policy edit in that file
  goes. The apply-side handler reads the entry's own `kind` from the live policy before doing anything
  and refuses outright unless it is `temporal` or `policy` - proven by calling the handler directly (not
  through the UI) against a `structural` entry and getting a refusal, and against a real `temporal` and a
  real `policy` entry on the live gateway and having each actually disappear from `deny:` afterwards,
  with `providers.yaml` still parsing and the proxy still healthy. The card's own UI reflects the same
  split rather than one generic 'remove this ban' button: only rows whose `kind` is `temporal` or
  `policy` offer a lift action at all."
generated_by: owner-request
proposed_on: 2026-09-15
---

# What is left is the one thing that changes anything

The Policy card now says what kind of ban every row is and how long it honestly lasts, and it says what
a substring rule actually matches. None of that lets the owner do anything: the card is still a read-only
mirror of a file he can only change by hand, over ssh, on a host that has no mirror mounted and answers
nothing from the network. His own question on seeing `-contributor` on the card - «Чиє рішення?» - is
now answerable from the row itself; his other implicit ask, to be able to revisit that decision from
where he read it, is not.

## Why this is not a simple "add a delete button"

The gateway is deliberately unreachable except through the relay `provider-request-carry` already
carries provider secrets over, for the reason its own header states: nothing pushes into 104, only a
timer on the hypervisor pulls requests out of 109 and pushes results back. A deny-lift has no secret in
it, but it is the same *kind* of action - a panel-initiated edit to `/etc/litellm/providers.yaml` - and
belongs on the same carrier, through the same `policy_write()` doorway `provider-apply` already uses for
every other policy edit it makes (parse-checked, comment-preserving, atomically replaced, backed up).

The safety property that makes this safe to build at all already exists one layer down: the nightly
re-check this pair of tasks shipped can probe a `structural`/`capability` entry and record what it found,
but it is built so that **nothing it does can lift one** - only a human editing the file by hand could,
before this task, and only intentionally. A panel write path is the first automated way a person (not a
clock, not a probe) could remove a ban with one click, and it must not become a shortcut to removing the
wrong kind of ban by accident. The apply-side handler - not the button, not the row's own visibility -
has to be the thing that refuses a `structural`/`capability`/unclassified lift, because the UI is
advisory and the handler is the actual gate.

## What is left, concretely

1. A request shape on the existing relay naming the deny key to lift (`devtools-stacks/litellm/
   requests/<id>.json`, the same directory and cadence `provider-request-carry` already carries).
2. An apply-side handler in `devtools-stacks/litellm/provider-apply` that reads the entry's own `kind`
   from the live policy, refuses anything that is not `temporal` or `policy`, and otherwise removes the
   entry from `deny:` through `policy_write()` - by line, the way `policy_forget()` already does, not by
   `yaml.safe_dump()`-ing the whole file back over itself (`rig-model-37`: that erased every comment in
   the policy the last time a writer did that).
3. A panel-side action and UI that offers a lift only on rows whose `kind` is `temporal` or `policy`,
   through the same request-writing convention `provider_request()` already uses in `review-server`.

Proven the way the done half of this pair was proven: on the live gateway, with a real `temporal` and a
real `policy` entry actually lifted, a `structural` entry's lift refused by the handler directly (not
just by the UI not offering the button), `providers.yaml` still parsing, and the proxy still healthy
afterward.

## Closed 2026-10-13 (triage): merged into rig-panel-2026-10-04-settings-s06-the-owner-pauses-a-provider-and-bans-a-model

Every requirement and acceptance item was carried to the target under `## Merged from rig-panel-2026-09-15-the-deny-list-does-not-say-what-kind-of-ban-each-row-is.md (2026-10-13)`.
