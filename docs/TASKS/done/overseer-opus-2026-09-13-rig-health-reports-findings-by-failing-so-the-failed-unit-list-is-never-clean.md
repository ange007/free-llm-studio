---
id: overseer-opus-2026-09-13-rig-health-reports-findings-by-failing-so-the-failed-unit-list-is-never-clean
project: free-llm
source: overseer-opus-pass
severity: minor
evidence:
  - "`rig-health.service` is the only failed unit on the gateway, and it is failed right now: `pct exec 104 -- systemctl list-units --state=failed --no-legend` -> `● rig-health.service loaded failed failed Перевірка стенду: дублікати маршрутів, неміряні ланки, платне на чолі`. (`pct exec 109 -- systemctl list-units --state=failed` and the hypervisor's own return nothing; `systemctl is-system-running` on serv1 -> `running`.)"
  - "It has failed on every one of the last three daily runs, and each time the only reason is that it *found* something: `Sep 11 06:10:13 rig-health[100140]: === needs attention ===` then `Main process exited, code=exited, status=1/FAILURE`; identically `Sep 12 06:10:13 rig-health[140339]` and `Sep 13 06:10:15 rig-health[8238]`. There is no crash, no traceback, no missing dependency - the last thing it prints before exiting 1 is its own advice line, `what to run: model-plan --apply --write --reprobe   (rebuild the chains)`."
  - "One of the three findings is permanent by construction: `[!] the OpenRouter credit is nearly spent: $-0.20` appears on all three days, and `/etc/litellm/openrouter-credits.json` (mtime 07:15:48) reads `\"left\": -0.19999795200000037, \"floor\": 1.0` - a balance below the floor cannot rise on its own, so this warning fires every day forever until someone tops up or changes the floor."
  - "It carries an `OnFailure` drop-in (`/etc/systemd/system/rig-health.service.d/50-notify-on-failure.conf`) which therefore fires daily on a non-failure: `Sep 13 06:10:15 systemd[1]: rig-health.service: Triggering OnFailure= dependencies.`"
  - "The notifier's own dedupe is what stops this being a daily Telegram message, and it is working: `Sep 13 06:10:16 openwebui sh[8284]: held: this kind of failure has been reported before and has not repeated 3 times in 6 h yet`. On 2026-09-12 it did send: `sent as 119390833/258, -1004363991898/10919`."
acceptance: "`pct exec 104 -- systemctl list-units --state=failed` is empty on a day when `rig-health` ran and printed a `needs attention` block - i.e. findings are reported through output and/or the notifier, and a non-zero exit is reserved for the tool actually failing. Verified by one `rig-health` run whose output still shows its findings, followed by `systemctl is-failed rig-health.service` returning `active`/`inactive` rather than `failed`."
generated_by: overseer-opus-pass
proposed_on: 2026-09-13
---

# `rig-health` signals "I found something" by exiting 1, so the gateway's failed-unit list is permanently dirty

`systemctl list-units --state=failed` on 104 has exactly one entry, and it has had one every day:

    ● rig-health.service   loaded failed failed   Перевірка стенду: дублікати маршрутів, ...

Nothing is broken. The tool ran, did its job, found three things worth a human's attention, printed them,
and exited 1 to say so:

    Sep 13 06:10:15  === the rig's state ===
    Sep 13 06:10:15    catalogue: 245 models from 7 services
    Sep 13 06:10:15  === needs attention ===
    Sep 13 06:10:15    [!] identical routes ...: code x2, plan x2, reasoning x2, review x2
    Sep 13 06:10:15    [!] tier review is led by a paid model (deepseek-v4.1-flash) - no free one passed today
    Sep 13 06:10:15    [!] tier reasoning is led by a paid model (glm-5.3) - no free one passed today
    Sep 13 06:10:15    [!] the OpenRouter credit is nearly spent: $-0.20
    Sep 13 06:10:15  systemd[1]: rig-health.service: Failed with result 'exit-code'.

The same on the 11th and the 12th.

## Why it is worth fixing even though nothing is wrong

Because it burns the cheapest health signal the rig has. "Is any unit on the gateway failed?" is a
one-command question with a yes/no answer, and on this host the answer is permanently *yes* for a reason
that is not a failure. A genuine `rig-health` crash — a traceback, a missing `psql`, an unreadable
`config.yaml` — would land in exactly the same state and look exactly the same in `list-units`. It is the
same reason a smoke alarm that chirps every day stops being a smoke alarm.

And at least one of its findings can never clear: `the OpenRouter credit is nearly spent: $-0.20`
against `"floor": 1.0`. A negative balance does not recover by itself, so that line — and therefore the
non-zero exit — is guaranteed daily until someone tops the account up or lowers the floor.

## The notifier is fine, and that is worth saying

This is *not* an alert-storm finding. `rig-notify`'s dedupe caught it on the 13th —
`held: this kind of failure has been reported before and has not repeated 3 times in 6 h yet` — which is
`rig-health-16`'s work behaving exactly as designed. The cost is confined to `systemctl`'s own view.

## Two ways to satisfy the acceptance

Either `rig-health` exits 0 when its findings are advisory and reserves 1 for its own failure, or the
unit tolerates the advisory code (`SuccessExitStatus=1`) and the `OnFailure` notifier is driven from
something else. Both are small; the acceptance line does not prescribe which.

---

> A draft, not a task. Written by an Opus overseer pass on 2026-09-13 from live `systemctl` and journal
> output on LXC 104, not from a digest.

## Resolution (2026-09-14)

Took the first of the two options: fixed the exit-code semantics in `devtools-stacks/litellm/rig-health`
itself, matching the contract `model-watch`'s own docstring states verbatim — *"Exit codes follow the
contract: 0 measured something or found nothing to do, 1 could not read what it needs. A model failing is
data, not an error."* — and confirmed against `model-watch`'s `main()`, which returns 1 only for "no gateway
key" / "the proxy did not answer", and 0 even when its own `problems` list is non-empty.

`rig-health` mixed the two kinds of finding into one `problems` list: genuine inability to read what it
needs (`config.yaml`/`providers.yaml`/`model-catalog.json`/`bench-big.json` failing to open or parse) sat
next to advisory findings about the rig's state (duplicate routes, a paid model leading a free tier, a low
OpenRouter balance) — and any non-empty list, of either kind, produced `return 1`. Split them: a new
`errors` list holds the "could not read" cases (three call sites: `load_json`, `routes_from_config`,
the `providers.yaml` parse), `problems` keeps the advisory findings, both are still printed under the same
`=== needs attention ===` block and the same "what to run" advice, but the exit is now `1 if errors else 0`.

**Before** (live, `pct exec 104 -- /usr/local/bin/rig-health; echo EXIT=$?`, unmodified script):
finding the same three advisories as the task's evidence (identical routes, two paid-led tiers, OpenRouter
credit at $-0.20) → `EXIT=1`.

**After** (same command, patched script, same live state — three advisories unchanged, still printed under
`=== needs attention ===`): `EXIT=0`. A separate offline check (module loaded with `CONFIG` pointed at a
nonexistent path) confirmed a genuine read failure still prints `[!] config.yaml does not parse: ...` and
returns `EXIT=1` — the distinction the acceptance line asks for is real, not just "always 0 now".

**Live systemd proof**, on the gateway (LXC 104, `serv1` → `pct exec 104`), the acceptance line's own
command:

    # before: systemctl list-units --state=failed --no-legend
    ● rig-health.service   loaded failed failed   Перевірка стенду: ...

    # systemctl reset-failed rig-health.service && systemctl start rig-health.service
    # after:
    $ systemctl is-failed rig-health.service
    inactive                                        # was: failed
    $ systemctl list-units --state=failed --no-legend
    (empty)
    $ systemctl is-system-running
    running

The run that produced this was not a no-op: its journal shows the same class of finding as the task's
evidence (`code: the tier is led by a paid model (glm-5.3-flash)`, `identical routes in the config: code,
plan, reasoning, review`, from the unit's second `ExecStart`, `chain-audit`) — findings were reported
through output exactly as the acceptance line requires, and the unit still ended `inactive`, not `failed`.

One wrinkle worth recording: the live `/usr/local/bin/rig-health` had already drifted from this repo's copy
before this fix — an out-of-band `User-Agent` installer for outbound HTTP, absent from the committed file
and from this file's own git history (one commit ever touches it). Deploying required patching the live
file's own text in place (a small local Python script doing the same string replacements as this diff,
backed up first as `rig-health.bak-pre-exitcode-fix`, removed once the live syntax and behavior were
confirmed) rather than overwriting it with the repo's version, so the pre-existing live fix was not lost.
That drift itself is untouched by this task — reconciling it is a separate, neighbouring problem, not filed
here since it was not discovered as a measurable problem in its own right, only as a deployment obstacle.

No unit-side change was needed: `SuccessExitStatus` was not added, since the script-side fix already
satisfies the acceptance line.
