---
id: rig-panel-2026-09-16-the-deny-lists-kind-and-duration-reach-the-card
project: free-llm
source: owner-request
severity: minor
depends_on: rig-model-2026-09-16-a-ban-that-does-not-say-what-kind-it-is-or-how-long-it-lasts
evidence:
  - "The read/render half of
    `docs/TASKS/proposed/rig-panel-2026-09-15-the-deny-list-does-not-say-what-kind-of-ban-each-row-is.md`,
    split out because the write-path half (a panel action that can lift a `temporal`/`policy` entry
    through the existing provider-request relay) is real, separate work on `provider-apply` on the
    gateway and deserved its own runway rather than a rushed policy-mutating endpoint tacked onto a
    render fix."
  - "`/api/dash/policy`'s row builder (`devtools-stacks/host-scripts/review-server:dash_policy`) built
    every deny row from `reason`/`tiers` only, even though the done half of this task
    (`rig-model-2026-09-16-...`) had already put `kind`/`until`/`recheck_after`/`recheck` on every entry
    in `/etc/litellm/providers.yaml`. `drawPolicy()` derived an age from a regex over the reason text's
    own embedded date and flagged anything >= 14 days amber regardless of kind - so a `policy` decision
    from three weeks ago and an expired `temporal` daily limit read identically."
  - "`providersOf()` (the existing 'which baskets serve this model' lookup) had two bugs found while
    wiring the new fields in, both measured against the live catalogue on 2026-09-16.  First: the
    server marks a suffix rule with a leading `*` for the reader (`shown` in `dash_policy`), and that
    mark was never stripped before the substring match - `providersOf('*-contributor')` matched
    nothing, so the row the owner specifically asked to see ('Тут навіть нема списку які це моделі')
    showed no catalogue entries at all. Second, the fallback used `Array.find()`, so a fragment
    matching more than one catalogue id silently returned only the first - `-contributor` matches
    `muse-spark-1.2-contributor` (baskets `opencode-go`, `cline_pass`) and
    `muse-spark-1.3-contributor` (baskets `opencode-go`, `cline_pass`, `zenmux`), five basket-entries
    across two ids in total, and the old code would have shown at most one of the two ids even once the
    `*` bug was fixed."
acceptance: "`/api/dash/policy` forwards `kind`/`until`/`recheck_after`/`recheck` for every deny row.
  The Policy card renders a `kind` column and a duration read from those four fields rather than from a
  regex over the reason text: `temporal` shows `until <date>`, flagged only once that date has passed;
  `structural`/`capability` show `indefinite - next check <date>`, worded so it is never read as an
  expiry, flagged only once the check is overdue; `policy` shows `indefinite - a decision, not a
  measurement` and is never flagged by age; an absent `kind` always renders as `unclassified - needs a
  human decision`, flagged regardless of date. A substring/fragment deny key shows every catalogue id it
  currently matches, each with its own baskets, not just the first one found. Proven on the live
  gateway and panel, both languages, one row of each kind."
generated_by: owner-request
proposed_on: 2026-09-15
closed_on: 2026-09-16
closed_by: rig/.deny-kind-rendering-on-the-policy-card.py
---

# The data existed; the card still asked a regex what a person had already written down

The done half of this pair of tasks put a `kind` on every one of the 32 deny entries and gave each an
honest duration - `until` for a window a clock reopens, `recheck_after` for a date worth a fresh look
without the ban lapsing, `recheck` for what the nightly re-check found. None of that reached
`/api/dash/policy`: the row builder still read `reason`/`tiers` only, and the card still derived an age
from a regex over the reason text's own embedded date, flagging anything two weeks old amber regardless
of what kind of thing it was. A `policy` decision from three weeks ago and a `temporal` ban that expired
the same evening it was written looked the same.

## What changed

`dash_policy()` now reads `kind`, `until`, `recheck_after` and `recheck` off every dict-shaped deny rule
and forwards them alongside `reason`/`tiers`/`decided`/`age_days` (kept, for the two rows that carry no
`kind` at all - the only date-ish thing known about them).

`drawPolicy()` renders a `kind` column and a duration read from the four fields, per kind:

| kind | rendered duration | flagged when |
|---|---|---|
| `temporal` | `until <date>` | the date has passed |
| `structural` / `capability` | `indefinite — next check <date>` | the check is overdue |
| `policy` | `indefinite — a decision, not a measurement` | never |
| absent | `unclassified — needs a human decision` | always |

The old `>= 14 days` amber pill and its regex-over-reason-text derivation are gone for every row that
carries a `kind`. The two unclassified rows are flagged `err` (not `wait`) on purpose - not "look again
later", "nobody has decided what this is yet" - and the flag does not depend on age, because there is no
honest age to flag by for a row with no kind.

`providersOf()`, the existing lookup that shows which baskets serve a model, had two bugs fixed in the
same pass: the leading `*` a suffix rule is shown with (`*-contributor`) was never stripped before the
substring match, so the fallback matched nothing for exactly the rows it exists for; and it returned
only the first matching catalogue id via `Array.find()`, so a fragment matching more than one id (as
`-contributor` does) silently hid the rest. Both fixed: the mark is stripped, and every matching id is
returned with its own baskets.

## Live proof

`/api/dash/policy` on the live panel (192.168.1.232), after the patch and a `systemctl restart
review-server`:

```
{"model": "gemini-3.5-flash", ..., "kind": "temporal", "until": "2026-09-16", "recheck_after": null, "recheck": null}
{"model": "kimi-k2.6", ..., "kind": "structural", "until": null, "recheck_after": "2026-10-16", "recheck": null}
{"model": "codestral-2508", ..., "kind": "capability", "until": null, "recheck_after": "2026-10-07", "recheck": null}
{"model": "*-contributor", ..., "kind": "policy", "until": null, "recheck_after": null, "recheck": null}
{"model": "minimax-m3", ..., "kind": null, "until": null, "recheck_after": null, "recheck": null}
{"model": "nvidia_nim/moonshotai/kimi-k3", ..., "kind": null, "until": null, "recheck_after": null, "recheck": null}
```

The deployed `denyDuration()`/`providersOf()` run against these live rows, both languages:

```
uk: gemini-3.5-flash       (temporal)     -> "до 2026-09-16"
uk: kimi-k2.6              (structural)   -> "безстроково — наступна перевірка 2026-10-16"
uk: codestral-2508         (capability)   -> "безстроково — наступна перевірка 2026-10-07"
uk: *-contributor          (policy)       -> "безстроково — рішення, не вимір"
     owners: muse-spark-1.2-contributor: opencode-go, cline_pass;
             muse-spark-1.3-contributor: opencode-go, cline_pass, zenmux
uk: minimax-m3             (unclassified) -> "без типу — рішення людини" (pill class err)
uk: nvidia_nim/moonshotai/kimi-k3 (unclassified) -> "без типу — рішення людини" (pill class err)

en: gemini-3.5-flash       (temporal)     -> "until 2026-09-16"
en: kimi-k2.6              (structural)   -> "indefinite — next check 2026-10-16"
en: codestral-2508         (capability)   -> "indefinite — next check 2026-10-07"
en: *-contributor          (policy)       -> "indefinite — a decision, not a measurement"
     owners: muse-spark-1.2-contributor: opencode-go, cline_pass;
             muse-spark-1.3-contributor: opencode-go, cline_pass, zenmux
en: minimax-m3             (unclassified) -> "unclassified — needs a human decision" (pill class err)
en: nvidia_nim/moonshotai/kimi-k3 (unclassified) -> "unclassified — needs a human decision" (pill class err)
```

`curl http://127.0.0.1:8099/dash` -> 200, `/api/dash/catalogue` -> 42009 bytes, `systemctl is-active
review-server` -> active. Gateway: `curl http://127.0.0.1:4000/health/liveliness` -> `"I'm alive!"`.
`/api/dash/rooms` still lists the same four rooms - the restart is of the dashboard reader only, and
touches nothing that runs a room.

## What is not in this

Lifting a `temporal`/`policy` entry from the panel - the write-path half of the original proposal - is
not built here. It needs a new request shape on the existing provider-request relay
(`devtools-stacks/litellm/requests/`, carried by `provider-request-carry`, applied by
`devtools-stacks/litellm/provider-apply` on the gateway) and a kind-based refusal enforced in the
apply-side handler itself, not only in the UI - real, separate work on a file three timers already
write to, on a host reached only through the relay. See
`docs/TASKS/proposed/rig-panel-2026-09-15-the-deny-list-does-not-say-what-kind-of-ban-each-row-is.md`,
narrowed to exactly that in the same commit as this file.
