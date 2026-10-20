---
id: rig-model-2026-09-16-a-ban-that-does-not-say-what-kind-it-is-or-how-long-it-lasts
project: free-llm
source: owner-request
severity: minor
evidence:
  - "The owner's own reading of the panel's Policy card, 2026-09-15/16, on seeing bans made 35+ days ago
    still in the table: that table and the recovery behaviour need fixing, and a duration status should be
    added - «на скільки виключено»."
  - "Measured live on the gateway, `/etc/litellm/providers.yaml`, 2026-09-16 01:24: **32 deny entries, and
    not one of them carried an `until`, a `kind` or a re-check date of any sort**. The whole table read
    `unstated` in the duration column. The oldest, dated by their own reason text: `kimi-k2.6` 36 d ('NIM
    returns 404 for this model - checked twice on 2026-08-11'), `gemini-3.1-pro-preview` 36 d, `inkling`
    35 d, `step-3.7-flash` and `muse-glimmer-30b` 34 d, `llama-3.3-70b` 31 d ('Groq retires it on
    2026-08-16' - a date that has itself passed), `dots-3-note-preview` 30 d, `stealth/ox-alpha` 23 d,
    `muse-spark-1.2-contributor` 23 d, `-contributor` 12 d."
  - "Both shapes the fix needs already existed in this same file and neither had ever been applied to the
    deny map. `pin_head` entries carry `until:` and are lifted when it passes - four live at the time
    (`reasoning -> gemini`, `plan -> cloud-fast`, `code -> vision`, `review -> ministral`, all
    `until: '2026-09-16'`). And `model-daily-cap` already removed a deny entry when the provider's day
    rolled over (`current_blocks` / `drop_block` / `expiry_day`) - the exact re-check-and-lift behaviour
    asked for, already live, scoped to one kind of ban out of four."
  - "Three flaws were found by building the re-check and running it, each of which would have made the
    recovery report a false recovery. (a) `probe_route`'s verdict was
    `re.search(r'\\bok\\b', output) or result.returncode == 0`, and `model-probe` reports per route in its
    output and **always exits 0** - so the helper answered 'it answers' for every route that was not a 402
    or a 429. Measured: `model-probe --force nim:moonshotai/kimi-k2.6` printed `FAIL 221 ms HTTP 404 Not
    Found` and exited 0, and the first run of the new re-check duly reported a route 404ing for 36 days as
    having come back. Two callers read that verdict - `check_pauses`, which *lifts a pause* on it, and the
    new re-check. (b) `route_for` ignores a deny entry's own `providers:` scope: `mistral-large-2512` is
    denied on `mistral` for a `403 tier_not_allowed` against our subscription, and `route_for` resolves it
    to `zenmux:mistralai/mistral-large-2512` - a different vendor on a different account. `kimi-k2.6` has
    six routes in the catalogue and is denied on one. (c) `bash -lc` carries this host's coloured MOTD
    banner into the probe output, and the first recorded outcome began `\\x1b[1mOpen WebUI LXC
    Container...`, which YAML rejects outright (`unacceptable character #x001b`)."
acceptance: "Every deny entry says what kind of ban it is, carried in the policy rather than derived from
  its prose, and says honestly how long it lasts: a real `until` where a clock reopens the window, an
  explicit re-check date where nothing but a fresh measurement will, and no date at all on a decision a
  person made. Something re-checks the expirable-but-not-temporal bans on a schedule and reports what it
  found. Nothing automatic can lift a structural or a policy ban. The existing entries are classified one
  by one from their own recorded reasons, and anything ambiguous stays denied and is named rather than
  guessed. Proven on the live gateway, with the policy still parsing and the proxy healthy."
generated_by: owner-request
proposed_on: 2026-09-16
closed_on: 2026-09-16
closed_by: rig/.deny-kinds-and-recovery-2026-09-16.py
---

# Thirty-two bans, four kinds, and no answer to "for how long"

The Policy card showed the owner thirty-two rows with one date column, and the date meant something
different in every row: for a daily limit it was an expiry that had passed the same evening, for a 404 it
was the day somebody looked, for `-contributor` it was the day he decided. Nothing in the file said which,
so nothing could treat them differently — and the one thing in the rig that lifts a ban when its cause is
gone only knew how to do it for the daily limits it writes itself.

## Four kinds, not three

The proposed task named three. Classifying all thirty-two from their own reasons turned up a fourth, and
it is the largest group:

| kind | live count | what it means | duration it carries | may be auto-lifted |
|---|---|---|---|---|
| `temporal` | 3 | a window a clock reopens | `until: <date>` | **yes** — as it always has been |
| `structural` | 9 | the route is gone, or our account cannot reach it | `recheck_after: <date>` | no |
| `capability` | 13 | the model answers, and cannot do our work | `recheck_after: <date>` | no |
| `policy` | 5 | a judgement a person made | *no date at all* | **never** |
| unclassified | 2 | ambiguous from its own text | none | no (an unlabelled entry behaves exactly as before) |

`capability` is not a cosmetic split. Thirteen of the thirty-two are models that answer perfectly well and
cannot do agent work — "does not call tools", "prose at agent request size", "25-130 s per answer —
hanging, not thinking". Calling those `structural` would tell the owner the route is gone about a route
that answers in a second, and calling them `temporal` would auto-lift them. They get structural's posture
and their own honest duration.

The five `policy` entries are `-contributor` and `muse-spark-1.2-contributor` (the data-collection
decision of 2026-09-04, and the provider's own `403 DataPolicyError` confirming it), plus `kimi-k3`,
`qwen3.8-max` and `grok-4.5` — "16 / 27 / 20 requests a day on the subscription — plan-paid only", which
are not bans at all but a deliberate decision to keep a scarce paid allowance for the lane that needs it.
`model-daily-cap.drop_block` already called `kimi-k3` "a permanent decision" in prose; now the file says so.

## An expiry and a re-check are different things

This is the distinction the whole design turns on. `until` is when the ban **stops**. `recheck_after` is
when our **confidence** in it stops — the ban stands past it; what is due is a fresh look. A 404 route is
worth re-probing monthly without the ban being "temporary", and giving it a fake `until` would be the same
lie as leaving the column blank. So:

* `temporal` → `until`, written by `add_block` as the parked day plus one, because an allowance parked on
  the 15th reopens on the 16th. It is a **declaration**, not the trigger: what actually lifts the entry is
  still the dated reason read by `expiry_day`, unchanged. A second mechanism for removing a ban is a
  second way to remove the wrong one.
* `structural` → `recheck_after` at 30 days. `capability` → 21 days, which is `model-widen`'s own
  `RETRY_AFTER_DAYS`, this rig's already-argued number for how long a negative tool-call verdict is
  remembered before a model is worth asking again.
* `policy` → nothing. There is no measurement that overturns it.

## `kind` is a brake, never an accelerator

The safety invariant, and the reason labelling a live policy is not frightening: `expiry_day` returns
`None` for `structural`, `capability` and `policy` whatever the prose says, and **nothing anywhere lets a
`kind` create an expiry** — `kind: temporal` still has to be backed by a dated daily-limit reason to be
lifted. So labelling can only ever reduce what is automatically removed. A mislabelled entry costs a ban
that outlives its cause, which is the complaint this work answers; the other direction would cost a
re-opened dead route, a failed room and real requests, and is closed off structurally rather than by care.
`drop_block` carries a second, redundant lock on the same ground, deliberately: a ban the owner made and a
tool lifted is the one failure here that cannot be walked back by reading a file.

## Where the recovery lives, and what it may not lift

`model-daily-cap --recheck`, on a new nightly `model-deny-recheck.timer` at 03:50, `--recheck-max 3`. It
extends the tool that already owns lifting rather than adding a fourth concurrent writer to a file three
timers already edit every few minutes.

It **never lifts anything**. `structural` entries are probed — "does this route exist" is what a liveness
probe measures — and a route that answers is reported `[!!]` to `rig-notify` and left denied, because the
task this closes asks for the opposite conclusion: «це мало б перевіритись декілька разів (може декілька
днів підряд)», and the durable fix is to take the model out of the catalogue, not to put a rule back in
play. `capability` entries are listed as due and never probed, because one cheap liveness probe cannot
re-decide "does not call tools" — it would answer `ok` for all thirteen. `policy` entries are not in the
re-check's kind set at all: never probed, never touched.

## Three near-misses, all caught before they shipped a wrong answer

Building the probe path found three separate ways it would have reported a false recovery, all in the
evidence above: a verdict helper that called every non-429 route "answering" because `model-probe` always
exits 0; a route resolver that would have probed `mistral-large-2512` at **zenmux** and reported our
Mistral subscription ban as lifted; and the host's MOTD banner writing an ANSI escape into the policy. The
first of those was live and pre-existing — `check_pauses` lifts a pause on that same verdict — and is
fixed here. All three were found because the re-check was first run against a **copy** of the live policy,
which is the only reason the third one did not make `providers.yaml` unparseable for every tool on the
gateway.

## Live proof

Deny map before, on the live gateway:

```
32 entries: (none) 32
entries carrying an `until`: 0
```

After:

```
model                              kind        until        for how long
-contributor                       policy                   indefinite - a decision, not a measurement
gemini-3.5-flash                   temporal    2026-09-16   until 2026-09-16 (today)
kimi-k2.6                          structural               indefinite - next check 2026-10-16
step-3.7-flash                     capability               indefinite - next check 2026-10-07
minimax-m3                         (none)                   unstated
...
32 entries: (none) 2, capability 13, policy 5, structural 9, temporal 3
entries carrying an `until`: 3
```

The re-check path, run live against a copy with three dates pulled back to yesterday — one structural, one
capability, one policy (the policy entry given a `recheck_after` on purpose, to prove it is skipped on its
kind and not merely because it happens to carry no date):

```
scoped_route_for('mistral-large-2512', ['mistral']) -> None   (route_for -> zenmux:mistralai/mistral-large-2512)

kimi-k2.6 (structural) still refuses (249 ms HTTP 404 {"status":404,"title":"Not Found",") - denied, next check in 30 days
mistral-large-2512 (structural): due since 2026-09-15, deferred - 1 probes is this run's budget
step-3.7-flash (capability): a re-check has been due since 2026-09-15 - it needs a tool-call bench, not a
                             liveness probe, so nothing was spent on it here

deny keys: 32 -> 32
no entry was removed by the re-check - nothing was lifted
```

`-contributor` does not appear at all: a `policy` ban is not in the re-check's kind set, so a planted
re-check date does not even make it a candidate. `providers.yaml` parses, `curl
http://127.0.0.1:4000/health/liveliness` → **200**, and `model-daily-cap --recheck --dry-run` runs the
whole pass clean with nothing due until 2026-10-07.

Cost: **three provider requests**, all to NIM, all HTTP 404 — two through the re-check path and one direct
`model-probe` to confirm by hand that the first "it answered" was the helper lying. No re-plan was run:
this change alters no routing, and `model-plan --apply --write` is not needed for it to take effect.

## What is left, and for whom

The panel half is deliberately not done here — the data now exists so that the display has something true
to show. The fields a renderer can read off `/api/dash/policy`, per deny entry: **`kind`** (one of
`temporal`, `structural`, `capability`, `policy`, or absent), **`until`** (temporal only), and
**`recheck_after`** and **`recheck`** (structural and capability; `recheck` is the last outcome, e.g.
`'2026-09-16: nim:moonshotai/kimi-k2.6 - 249 ms HTTP 404 ...'`). See
`rig-panel-2026-09-15-the-deny-list-does-not-say-what-kind-of-ban-each-row-is`, which is now narrowed to
the display and the write path.

Two entries are deliberately unlabelled and stay denied, reported rather than guessed:

* **`minimax-m3`** — "100% failure on 6 of the last 8 measured days, all throttled or failed" on the
  opencode-go route. The route exists and our account can call it, so not structural; the model answers
  elsewhere, so not the model's capability.
* **`nvidia_nim/moonshotai/kimi-k3`** — names a *daily* allowance ("16 requests a day ... it took 169 -
  spent") and in the same breath says "it answers 0 of them". Labelling it temporal would auto-lift
  nightly a route that answered none of 169 requests.

`llama-3.3-70b` and `dots-3-note-preview` and `stealth/ox-alpha` have no route in the catalogue at all, so
their re-check will record exactly that and never spend a request — which is itself the answer the
catalogue-removal task is waiting for.
