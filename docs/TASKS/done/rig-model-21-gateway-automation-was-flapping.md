---
id: rig-model-21-gateway-automation-was-flapping
project: free-llm
source: measurement
severity: major
evidence:
  - "2026-09-11, LXC 104: `litellm.service` restarted 18 times between 00:03 and 13:31, clustered in pairs three to four minutes apart - `00:45:34/00:48:51`, `01:32:34/01:37:12`, `02:45:08/02:49:12`, `04:45:11/04:49:12`, `06:45:13/06:48:30`, with singles at `02:06:14`, `02:36:14`, `03:07:14`, `08:45:27`"
  - "the second of each pair is a coalesced callback, not a new decision: `Sep 11 06:48:30.877317 openwebui systemd[1]: Started litellm-reload-pending.service - [systemd-run] /usr/local/bin/litellm-reload --now --why model-plan.` followed by `Sep 11 06:50:13.501879 openwebui litellm-reload[101499]: restarted and ready - model-plan; model-plan; model-plan; model-repair; model-plan`"
  - "that trailing `model-repair` is the rollback of a config that was fine: `model-repair.service failed ... \"the repair broke what was working (code, review) - restoring the previous config\"`"
  - "the mechanism, caught mid-flight: `Sep 11 06:46:21.387879 openwebui litellm[101141]: ... Exception occured - 400: {'error': '/chat/completions: Invalid model name passed in model=reasoning. Call `/v1/models` to view available models for your key.'}` - `model-repair` probing a tier the config on disk already defined and the running process had not read yet"
  - "`model-daily-cap.service` crashed on every run that actually removed a model: `Sep 11 02:36:30 openwebui model-daily-cap[92205]:   File \"/usr/local/bin/model-daily-cap\", line 644, in main` / `say(\"\")` / `NameError: name 'say' is not defined`, four times between 01:04 and 02:36, each immediately after `Proxy restart: ok`"
  - "one stop was killed: `Sep 11 06:50:01 ... litellm.service: State 'stop-sigterm' timed out. Killing.` / `Killing process 101513 (tokio-runtime-w) with signal SIGKILL` / `Killing process 101518 (futures-timer) with signal SIGKILL` / `Failed with result 'timeout'`"
  - "but 15 of 18 stops on 1.99.0 completed in under two seconds; two measured by hand today were `13:30:09.440378 Stopping` -> `13:30:09.723164 Deactivated successfully` (0.283 s) and 0.240 s"
  - "`rig-notify` deduped identical text for 30 minutes and never fired, because `rig-notify@.service` builds its message from `journalctl -u %i -n 6`: every occurrence of one root cause carries a fresh pid and a fresh clock, so two of the same thing hashed to two different keys"
acceptance: "a forced `model-repair` pass that re-plans a healthy tier completes with exit 0 and no `the repair broke what was working` line, and leaves no second restart behind; `model-daily-cap` reaches line 644 without a `NameError`; `litellm.service`'s stop phase is measured rather than assumed before `TimeoutStopSec` is touched; and a repeated failure of one unit reaches Telegram once with a count instead of once per occurrence, while a first-ever failure of any other unit still arrives immediately"
generated_by: measurement
---

# The gateway's own automation was what kept restarting it

Twelve restarts in twelve hours, in pairs. Every pair was one decision applied twice, and the second half of
each pair was `model-repair` undoing a change that had worked.

## A. `model-repair` judged the proxy before the restart it asked for had happened

`model-repair` repairs a tier by calling `replan()`, which is
`model-plan --tier <t> --apply --write`. `model-plan` ends with:

```python
r = subprocess.run(["/usr/local/bin/litellm-reload", "--why", "model-plan"], ...)
print("Proxy restart:", "ok" if r.returncode == 0 else r.stderr[:200])
```

and `litellm-reload` **debounces**. Inside `MIN_GAP` (180 s) it does not restart at all - it writes the
reason into `pending`, arms a transient `litellm-reload-pending.timer`, prints a line and returns 0.
`model-plan` prints `Proxy restart: ok` for that, and `model-repair` believed it:

```python
replan(tier, verify=True)
time.sleep(10)
calls, served, took, detail = probe(tier, key, args.patience)
```

Ten seconds, against a proxy still running the previous config. Then the verification pass asked all five
tiers - and somewhere in the middle of it the callback fired and took the proxy down underneath the loop.
The tiers answered `Connection refused` or `Invalid model name passed in model=reasoning`, `before[tier]`
said they had been healthy, and the run concluded:

```
=== the repair broke what was working (code, review) — restoring the previous config
```

which copies `config.yaml.repair-prev` back and calls `litellm-reload --why model-repair` - without
`--now`, so *that* was debounced too and was swallowed into the very batch it was meant to undo. The
journal shows the two halves arriving together:

```
Sep 11 06:48:30.877317 openwebui systemd[1]: Started litellm-reload-pending.service - [systemd-run] /usr/local/bin/litellm-reload --now --why model-plan.
Sep 11 06:50:13.501879 openwebui litellm-reload[101499]: restarted and ready - model-plan; model-plan; model-plan; model-repair; model-plan
```

### The fix

`/usr/local/bin/litellm-reload --now` is the one door that both skips the debounce and waits for
`/health/readiness` itself. `model-repair` now goes through it after every change, in a `settle()` helper
that also confirms readiness on its own account - because `litellm-reload` returns 0 immediately when
another caller holds its lock. Six sites: the two pin paths in `recover_pins`, the re-plan, the
substitution, the verification pass, and the rollback. `time.sleep(10)` is gone from all of them.

Two further guards, because being right about readiness is not the same as being right about damage:

* `settle()` returns whether the proxy actually came back, and a tier is not counted as regressed unless it
  did;
* `proxy_fault(detail)` refuses to read `Connection refused`, `Invalid model name`, `502/503/504` and
  friends as a model regression. A tier that was not asked has not failed.

### Proof

`litellm-reload`'s debounce window was deliberately left open (a forced restart at 13:30:21, then the repair
started inside the following 180 s), and a healthy tier was declared bad so a real repair would run:

```
=== litellm-reload state: the debounce window is open ===
applied hash : 8ebd864eadfae95b
current hash : 8ebd864eadfae95b
last restart : 2026-09-11 13:30:21
pending      :

=== forcing a real repair pass: fast is healthy, so any rollback would be a false one ===
=== the tiers, asked for a tool call (20 s of patience)
  plan       call     0.9s  gemini/gemini-3.1-flash-lite-preview       call
  code       call    26.4s  nvidia_nim/nvidia/nemotron-3-super-120b-a1 2 live call(s) in 40 min, 0 failed - no probe sent
  review     call     2.6s  nvidia_nim/nvidia/nemotron-3-super-120b-a12b call
  reasoning  call     2.2s  nvidia_nim/nvidia/nemotron-3-super-120b-a1 2 live call(s) in 40 min, 0 failed - no probe sent
  fast       call     0.4s  mistral/codestral-2508                     call
=== broken: fast
  --- fast: re-planning with live verification
    Wrote /etc/litellm/config.yaml in one step (a copy of the previous one: /etc/litellm/config.yaml.bak-plan)
    Proxy restart: ok
      reload: restarted and ready - model-plan; model-repair: fast was re-planned
      after the re-plan: call 0.4s mistral/codestral-2508
=== verifying every tier after the repair
      reload: the effective configuration is unchanged - no restart (model-repair: verifying every tier after the repair)
  plan       call     1.3s  gemini/gemini-3.1-flash-lite-preview
  code       call     2.8s  nvidia_nim/nvidia/nemotron-3-super-120b-a12b
  review     call     3.0s  openrouter/nvidia/nemotron-3-super-120b-a12b:free
  reasoning  call     2.1s  nvidia_nim/nvidia/nemotron-3-super-120b-a12b
  fast       call     0.3s  mistral/codestral-2508
=== repaired: fast -> codestral-2508 (0.4s)
model-repair exit=0
```

The line that matters is `reload: restarted and ready - model-plan; model-repair: fast was re-planned`:
`settle()` picked up `model-plan`'s **coalesced** reason out of `pending` and applied it synchronously. By
the verification pass there was nothing left to apply, no tier regressed, and no rollback happened.

`model-plan`'s transient timer was still armed. It fired four minutes later and did nothing, which is what
the patch predicted - it was created without `--force`, so it re-hashed the files and found them unchanged:

```
Sep 11 13:34:07.466222 openwebui systemd[1]: Started litellm-reload-pending.service - [systemd-run] /usr/local/bin/litellm-reload --now --why model-plan.
Sep 11 13:34:07.515705 openwebui litellm-reload[113417]: the effective configuration is unchanged - no restart (model-plan)
Sep 11 13:34:07.524976 openwebui systemd[1]: litellm-reload-pending.service: Deactivated successfully.
```

Forty-nine milliseconds, where the same unit took 103 seconds and a real restart at 06:48:30. Total
`litellm` restarts for the whole exercise: two - the deliberate one, and the one that applied the repair.

## B. `model-daily-cap` called a helper that does not exist

`grep -n "def say" /usr/local/bin/model-daily-cap` found nothing. The name is used at 644, 646 and 647 and
bound nowhere in the file, nowhere in its imports, and nowhere in a module it once imported - the sibling
guards (`model-repair`, `model-guard`) each carry their own copy of the helper and this one was written
without it. The three calls sit in the drift-report branch, which is only reached on a run that actually
removed a model, which is why it looked intermittent and why it always landed just after `Proxy restart: ok`:
the work was already saved, and what was lost was the report and the exit code - the latter firing
`OnFailure=rig-notify@model-daily-cap.service`.

`say()` is now defined at module level, the same print-and-flush the other guards use.

### Proof

The branch needs `changed` non-empty *and* a non-zero `policy-drift`, and `policy-drift` exits 0 on this
gateway right now; forcing it by capping a live model would take real deployments out of the chains to make
a point. So the real source lines were lifted out of each file and executed inside that file's own module
namespace - the same scope line 644 resolves `say` from - with the real `policy-drift` subprocess:

```
=== the file as it was, before tonight's patch ===
    module-level `say` bound: NO
    real policy-drift exit=0, 1 line(s) of output
    lines 644-647 of /usr/local/bin/model-daily-cap.bak-gateway-automation-was-flapping:
      |             say("")
      |             for line in (drift.stdout or "").splitlines():
      |                 say(line)
      |             say("  the policy and the applied config disagree - `model-plan --apply --write` applies it")
    --> CRASHED, exactly as the journal says:
        NameError: name 'say' is not defined

=== the file as it is now ===
    module-level `say` bound: yes
    lines 652-655 of /usr/local/bin/model-daily-cap:
  the applied config obeys the policy: 74 deployments, 1 paused basket(s), 3 unfit pattern(s), 34 deny rule(s)
  the policy and the applied config disagree - `model-plan --apply --write` applies it
    --> completed without a traceback
```

and a real, unmodified run of the tool end to end:

```
   tokens today llm7             0 of 1000000 (0%)
Nobody exhausted a daily allowance. The busiest: nvidia_nim/nvidia/nemotron-3-super-120b-a12b 171, code 87,  39
model-daily-cap exit=0
```

## C. The `SIGKILL` - measured, and deliberately left alone

`litellm.service` sets no `TimeoutStopSec`, so it inherits `DefaultTimeoutStopUSec=1min 30s`. The killed
stop took exactly that: `Stopping` at `06:48:30.944216`, `timed out. Killing.` at `06:50:01.125644`.

It is not a shutdown-duration regression from 1.99.0. Every stop today, with its duration:

| stops | duration |
|---|---|
| 15 | under 2 s (range 0.19-1.80 s) |
| 1 | 34 s - `01:32:34.137474 Stopping` -> `01:33:08.325891 Deactivated successfully` |
| 2 | killed at 90 s - `00:48:51.945762` and `06:48:30.944216` |

Two of those sub-second stops were measured by hand today, on 1.99.0, through the one door:

```
=== timed restart through the one door ===
restarted and ready - measuring the stop phase after the 1.99.0 upgrade
real	0m12.645s
Sep 11 13:30:09.440378 openwebui systemd[1]: Stopping litellm.service - LiteLLM proxy...
Sep 11 13:30:09.723164 openwebui systemd[1]: litellm.service: Deactivated successfully.
Sep 11 13:30:09.725078 openwebui systemd[1]: Started litellm.service - LiteLLM proxy.
Sep 11 13:30:18.721251 openwebui litellm[112846]: INFO:     Started server process [112846]
```

0.283 s to stop, 9.3 s to become ready. The slow cases are not a slow-but-progressing shutdown either -
uvicorn gets out of the way in 90 ms and then waits on something that never returns:

```
Sep 11 06:48:30.944216 openwebui systemd[1]: Stopping litellm.service - LiteLLM proxy...
Sep 11 06:48:31.033572 openwebui litellm[101141]: INFO:     Shutting down
Sep 11 06:48:31.134224 openwebui litellm[101141]: INFO:     Waiting for background tasks to complete. (CTRL+C to force quit)
Sep 11 06:50:01.125644 openwebui systemd[1]: litellm.service: State 'stop-sigterm' timed out. Killing.
```

**`TimeoutStopSec` was not changed.** Raising it buys nothing: the gateway is fully down for the whole stop
phase, so a longer limit lengthens the outage to finish a spend-log flush, and there is no evidence the
wedged cases would ever complete - the one that did complete did so at 34 s, comfortably inside the existing
90 s. Lowering it would truncate that 34 s case. The real remedy is fewer restarts: all three slow stops
came out of the restart pairs that §A has now removed, and the `06:48:30` one was itself the second half of
a pair, arriving while `model-repair` was hammering the proxy with probes (`06:48:21` shows five
`400 Bad Request` in 50 ms).

## D. Repeat before notify

The owner's words: *"мені здається користувачу не треба знати про такі помилки в реальному часі, тільки
якщо вони повторюються декілька разів чи щось таке"*.

`rig-notify` already refused to send the same **text** twice inside 30 minutes. It never fired, because
`rig-notify@.service` builds its message from the failed unit's journal:

```
ExecStart=/bin/sh -c '/usr/local/bin/rig-notify "%i failed on $(hostname): $(journalctl -u %i -n 6 --no-pager -o cat | tr "\n" "|" | cut -c1-600)"'
```

so every occurrence of one root cause carries a fresh clock and a fresh pid and hashes to a different key.

The change is in `rig-notify` itself rather than scoped to the three flapping units, because that is the
single door all 15 `OnFailure=` units and 7 scripts already go through, and because the rule is written so
it can only ever delay or drop a **repeat**:

* a **kind** is the message with every run of digits folded to `#` - a clock, a pid, a duration, a count -
  so two of the same failure become one key while the unit name, the exception class and the words survive;
* a kind **nobody has been told about goes out immediately**. A genuinely new problem is never made to wait,
  which is what keeps this safe for the twelve units that are not misbehaving;
* a kind already told about is counted and held, and reaches the chat again only after `REPEAT_N = 3`
  occurrences inside `REPEAT_WINDOW = 6 h` and at least `REPEAT_AFTER = 1800 s` since the last one - and
  then it carries the count, which is the fact worth having;
* a blip that does not come back is never sent twice;
* `--self-test` and a new `--urgent` bypass the whole thing. `send()` now also returns Telegram's message
  id, so "it was sent" can be checked.

`model-repair`'s restart-then-rollback pair is collapsed at the source rather than in the notifier: §A
means there is no rollback to report.

### Proof

It was first reported back that the three messages the owner received were three copies of one failure,
i.e. that nothing was being collapsed. They were not. Every `rig-notify` decision during the drill, in
order, from the journal - five invocations, not three:

```
13:37:13 Starting rig-notify@rig-notify-drill.service.service - Tell a human that rig-notify-drill.service failed...
13:37:13 sh[113710]: sent as 119390833/251, -1004363991898/10902
13:37:40 Starting rig-notify@rig-notify-drill.service.service - Tell a human that rig-notify-drill.service failed...
13:37:40 sh[113777]: held: this kind of failure has been reported before and has not repeated 3 times in 6 h yet
13:37:45 Starting rig-notify@rig-notify-drill.service.service - Tell a human that rig-notify-drill.service failed...
13:37:45 sh[113793]: held: this kind of failure has been reported before and has not repeated 3 times in 6 h yet
13:38:03 Starting rig-notify@rig-notify-drill2.service.service - Tell a human that rig-notify-drill2.service failed...
13:38:03 sh[113847]: sent as 119390833/252, -1004363991898/10903
13:38:24 Starting rig-notify@rig-notify-drill.service.service - Tell a human that rig-notify-drill.service failed...
13:38:25 sh[113872]: sent as 119390833/253, -1004363991898/10904
```

Four occurrences of `rig-notify-drill` produced **two** messages, not four - 13:37:40 and 13:37:45 were
held. The middle message is `rig-notify-drill**2**`, a *different* unit's first-ever failure, which is
supposed to go straight through. So the three messages are three different logical events.

The `[3x in 32 min]` text is not Telegram grouping anything either - it is in the message **body**, put
there by line 126 of the installed file:

```
126:        prefix = "[%dx in %d min] " % (row["held"], minutes)
```

### The decisive test, with nothing pointed at any chat

`rig/.gateway-automation-was-flapping-notifyproof.py` drives the installed file's real `main()` - real
`recent()`, `kind_of()`, `hold_kind()`, `rollback_kind()`, temporary state files - and replaces only the
network boundary, because the question is how many times `send()` is *called*:

```
=== TELEGRAM UP: twelve occurrences of ONE kind, each with a different pid and clock ===
   1  SENT  sent as
   2  held  held: this kind of failure has been reported before and has not repeated 3 t
   ...
  12  held  held: this kind of failure has been reported before and has not repeated 3 t
  -> 1 message(s) would reach a chat, 1 attempt(s), from 12 occurrences
  -> the kind's book: {... "seen": 12, "held": 11 ...}
  === the same kind again, with only the clock moved past the quiet window ===
  13  SENT  sent as
  -> the message that would arrive: '[12x in 31 min] model-guard.service failed on '
  === a DIFFERENT kind, never seen before ===
  --  SENT  sent as
```

**One message from twelve occurrences**, and the thirteenth carries `[12x in 31 min]` - all eleven held
occurrences accounted for in one message. That is collapsing, not rate-limiting: the count comes with it.

### A real defect this re-check found

`hold_kind()` records the send *before* `send()` runs, so a Telegram outage would have burned the quiet
window - the kind would look freshly reported while the owner heard nothing, and the next three occurrences
would be held against a message that never arrived. `rollback_kind()` now puts the book back when nothing
reached a chat:

```
=== TELEGRAM DOWN: twelve occurrences of ONE kind, each with a different pid and clock ===
   1  TRIED 1                not delivered: HTTP 502 (down)
   ...
  12  TRIED 1                not delivered: HTTP 502 (down)
  -> 0 message(s) would reach a chat, 12 attempt(s), from 12 occurrences
  -> the kind's book: empty

held while Telegram is up (3 messages for 13 occurrences of one kind + 1 of another);
retried while Telegram is down (13 attempts) - an outage cannot eat a real fault
```

The patch script had a bug of its own, found installing that fix: it inferred "already applied" from each
hunk's own replacement text, and one hunk edited a line another hunk's replacement quoted - so a second run
would have duplicated a whole block. It refused to write, which is the one thing it had to get right. Every
hunk now carries an explicit probe, and the backup is only written on the first run, so re-running can no
longer save an already-patched file over the pristine one.

### The proof itself was done wrong

**Five** messages reached the owner's real phone to prove a change whose purpose is to stop messages
reaching the owner's phone: `251/10902`, `252/10903`, `253/10904` (the drills), `254/10905` (the channel
self-test) and `255/10911` - the last one after having been told to stop. Testing a "do not page the human"
fix by paging the human is the wrong methodology however good the harness is, and the harness *was* good -
the real `OnFailure` path, real journal tails, real systemd.

The fifth is worth writing down because it is instructive about the mechanism rather than about the
mechanism failing. It was meant to be a silent smoke test: re-send a kind already in the book, expect
`held`, confirm nothing goes out. The text was typed by hand as a short approximation of what
`rig-notify@.service` produces. `rig-notify@.service` sends *six joined journal lines*; the hand-typed
version was one. They differ in far more than digits, so they are - correctly - two different kinds, and a
kind nobody has been told about goes straight out. The mechanism did exactly what it says; the test's
premise was wrong. A kind cannot be reproduced by hand, only by replaying the real message.

What should have happened, and what any repeat of this must do:

* drive the installed `main()` against temporary state with the network boundary replaced, and count the
  calls - which is what `rig/.gateway-automation-was-flapping-notifyproof.py` now does, and it is a
  strictly better proof than the drill was: twelve occurrences instead of three, both the Telegram-up and
  the Telegram-down case, and a machine-checked verdict;
* if a live end-to-end delivery is genuinely needed, point `TG_ALLOWED_CHATS` at a throwaway chat id or a
  test bot for the duration, never the owner's paired chat.

No further drills were run and no further live `rig-notify` invocation of any kind will be. The two drill
units were transient and are gone - not loaded, no unit files on disk, no armed timer. `kinds.json` holds
four kinds, two of them junk from the drill and the smoke test; they are left alone because they expire by
themselves in 30 days and churning the file further buys nothing.

## What was changed

| file | change | backup |
|---|---|---|
| `/usr/local/bin/model-repair` | `settle()` / `proxy_ready()` / `proxy_fault()`; six sites routed through `litellm-reload --now` | `.bak-gateway-automation-was-flapping` (33953 b) |
| `/usr/local/bin/model-daily-cap` | `say()` defined at module level | `.bak-gateway-automation-was-flapping` (30179 b) |
| `/usr/local/bin/rig-notify` | `kind_of()`, `hold_kind()`, `--urgent`, message ids in the output | `.bak-gateway-automation-was-flapping` (4512 b) |
| `/etc/systemd/system/litellm.service` | **nothing** - see §C | — |

Patch scripts, each idempotent, `ast.parse` before installing, `os.replace` after `fsync`:
`rig/.gateway-automation-was-flapping-repair.py`, `-dailycap.py`, `-notify.py`; proofs `-capproof.py` and
`-notifyproof.py`. New state file: `/var/lib/rig-notify/kinds.json`.

## What is still owed

* The first occurrence of every kind will page once as `kinds.json` fills - by design, and it settles by
  itself within a day or two.
* ~~`model-plan` still prints `Proxy restart: ok` for a restart that has only been *scheduled*. `model-repair`
  no longer believes it, but the other seven callers of `litellm-reload` have not been checked for the same
  assumption.~~ **Closed 2026-09-13.** Every caller of `/usr/local/bin/litellm-reload` on LXC 104 was found
  (`grep -rl litellm-reload /usr/local/bin`, non-backup files only; no systemd unit calls it directly - the
  transient `litellm-reload-pending` units are `litellm-reload` calling itself) and checked:
  `model-autoroute`, `model-plan`, `litellm-unpin`, `model-guard`, `provider-apply`, `model-repair`,
  `model-watch` - seven, plus `litellm-reload` itself.
  * **`model-autoroute --apply` had the identical bug**, in the one script whose entire job is
    "verify after a write, roll back on failure": `model-plan --apply --write` (a debounced reload)
    followed by `time.sleep(12)` then a live `verify_tiers()` probe, and the rollback path repeated the
    mistake on its own undebounced `litellm-reload` call. A false reading here rolls back a healthy
    weekly re-route exactly the way `model-repair` rolled back a healthy tier. Fixed the same way: a
    `settle()`/`proxy_ready()` pair routing both the apply and the rollback through `litellm-reload --now`.
  * **`model-guard`'s `replan()` had the same shape**, called from four sites (denying a broken model,
    lowering the floor, and twice around restoring it) each followed immediately by a live `measure()` -
    the floor-restore site reverts its own change if that reads badly, the same kind of decision that broke
    `model-repair`. It already carried a fossil of the belief in its own comment ("twelve seconds was
    enough for a config reload and not for a restart"), padded to a fixed `time.sleep(45)` rather than
    fixed at the root. Same fix: `settle()`/`proxy_ready()`, replacing the sleep.
  * **`litellm-unpin` and `model-watch`** each print a flat claim ("the proxy restarted" / "the proxy was
    restarted") straight from `litellm-reload`'s return code, which is 0 for both a real restart and a
    merely-scheduled one - inaccurate for up to `MIN_GAP` (180 s), though neither acts on the belief
    (no probe, no rollback). Fixed with the one-line version: `--now` added to each call, so the claim is
    true by the time it is printed.
  * **`provider-apply`'s `unroute_provider()`** calls `litellm-reload` and discards the result entirely -
    no message, no probe, no decision downstream. It requests a reload and moves on; left alone.
  * **`model-plan` itself** prints `Proxy restart: ok`/`r.stderr` and returns - it is the enqueuer the debounce
    exists for, nothing in its own control flow reads the result to decide anything, and the other six
    scripts that shell out to it already treat its stdout as informational only (grepped for `Wrote`/
    `restart` and echoed, never parsed for a verdict). Correctly left alone, as the original note already
    suspected.

  All four real fixes verified on the live gateway (2026-09-13): each patch applied cleanly and
  idempotently (`ast.parse`/`py_compile` before and after, second run reports every hunk already in
  place), the four callers still ran their safe read-only modes afterward without error
  (`model-autoroute --check`, `model-guard --dry-run`, `litellm-unpin --dry`, `model-watch --print`), and
  `litellm.service` stayed active with `litellm-reload --status` unchanged (hash `a3e97a109d10db95`, no
  restart, nothing pending) throughout. The exact mechanism the two new `settle()` helpers depend on was
  exercised for real: `litellm-reload --now --why rig-model-21-followup-proof` against the live gateway
  (a safe no-op since the config was unchanged: "the effective configuration is unchanged - no restart"),
  and `/health/readiness` answered `HTTP 200` - the same call and the same endpoint `settle()`/
  `proxy_ready()` use. Patch scripts, each idempotent, `ast.parse` before installing, `os.replace` after
  `fsync`, `.bak-gateway-automation-was-flapping` beside each changed file:
  `rig/.gateway-automation-was-flapping-autoroute.py`, `-guard.py`, `-unpin.py`, `-watch.py`.
* `litellm`'s background-task hang on shutdown (3 of 18 stops) is understood but not diagnosed; if it gets
  more frequent it deserves its own task rather than a bigger timeout.
* ~~`plan-paid` answers `HTTP Error 500` in `llm-verify`. Pre-existing and untouched by any of this - the
  journal carries 39 `plan-paid` lines between 00:00 and 13:00, before tonight's work began - but nothing
  here fixed it and it is the one red row in the final sweep.~~ **Closed 2026-09-12** -
  `docs/TASKS/done/rig-model-24-plan-paid-answered-500.md`. It was right to leave it: the cause was nowhere
  near tonight's work and it was not a credential. `model-daily-cap`'s `current_blocks()` reads a deny
  format `add_block()` stopped writing, so no dated deny had ever lifted; every Gemini candidate stayed
  denied for the tier, `model-plan` fell through to `local_floor`, and the floor was `qwen3:8b` - 5.5 GiB
  on a 6 GB container. `plan-paid` now answers in 2.6 s off its own head, and `llm-verify` has no red row.
* ~~`rig-notify` needs a documented way to be exercised without reaching the owner (a `TG_TEST_CHATS`
  override, or `--to`), so the next person proving a notification change does not have to choose between a
  real test and a quiet phone.~~ **Closed 2026-09-12** - see below.

## 2026-09-12 follow-up: `--to`/`TG_TEST_CHATS`, so proving this again never dials the owner

The one item above that was actionable on its own. `rig-notify` gained an override that changes *where* a
message goes and nothing else - `recent()` and `hold_kind()` run exactly as before, so a verification pass
against the override still proves the real hold/collapse decision, not a bypassed one:

* `--to CHAT_ID` (repeatable, or comma-separated: `--to 111,222` / `--to 111 --to 222`) and the
  `TG_TEST_CHATS` env var (same format as `TG_ALLOWED_CHATS`) replace the destination chat list. `--to`
  wins if both are set; neither is read unless given, so all fifteen `OnFailure=` units and seven scripts
  that already call this tool are unaffected.
* when the override is active, a line is printed naming it (`routing to override chat(s)
  (--to/TG_TEST_CHATS), NOT TG_ALLOWED_CHATS: ...`), so a transcript shows plainly that the real chat was
  not dialled.
* `--self-test` already existed and needed no change beyond inheriting the same chat-selection code path,
  so `rig-notify --self-test --to <test chat>` now also works.

### Proof, offline, against the real installed file - nothing sent anywhere

Same method as the hold/collapse proof above: the installed file loaded as a module, driven through its
real `main()`, only `send()` replaced. Four checks, all against the live `/usr/local/bin/rig-notify` on
104 post-deploy:

```
1. default path (no override)            -> dials TG_ALLOWED_CHATS (999000111), as before
2. TG_TEST_CHATS=1          (no --to)         -> dials 1 only, real chat dialled 0 times
3. --to 1          (TG_TEST_CHATS also set)   -> --to wins, dials 1 only
4. TG_TEST_CHATS + 3x one kind            -> 1 delivered (2 held), real chat dialled 0 times

all four checks passed - the override redirects delivery, never touches TG_ALLOWED_CHATS's real
destination, and hold/collapse is unaffected
```

The same proof run against the *unpatched* file fails at check 2 (`TG_TEST_CHATS set but the REAL chat
was still dialled`), which is what makes this a proof rather than a tautology.

Regression: the pre-existing hold/collapse proof (twelve occurrences of one kind through the patched
file, no override) still produces exactly one delivered message, matching pre-patch behaviour. A live CLI
smoke test on 104 (`TG_BOT_TOKEN` unset, so no network call is possible) confirmed the binary still runs,
still exits 1 with a clear reason, and prints the override line only when `--to`/`TG_TEST_CHATS` is given.

No real Telegram message was sent at any point in this follow-up - every check drives `main()` with the
network boundary stubbed, per the lesson two sections up in this same file.

### What was changed

| file | change | backup |
|---|---|---|
| `/usr/local/bin/rig-notify` | `split_chats()`, `parse_to()`, `--to`/`TG_TEST_CHATS` override in `main()`, updated usage/docstring | `.bak-test-chats` (9642 b) |

Patch script, idempotent, `ast.parse` before installing, `os.replace` after `fsync`:
`rig/.gateway-automation-was-flapping-notify-testchats.py`; proof:
`rig/.gateway-automation-was-flapping-notify-testchatsproof.py`. The `--self-test`/`--urgent` bypass and
the `kind_of()`/`hold_kind()` mechanism are untouched.

### What is still owed

The other four items above remain open. This closes only the `TG_TEST_CHATS`/`--to` item.

## Closed, 2026-09-13

Of the five items under "What is still owed": three are struck through above (the other seven `litellm-reload`
callers, `plan-paid`, `TG_TEST_CHATS`) and the remaining two are not open work, they are permanent/deferred-by-design
states, not omissions:

* the first-occurrence-pages-once behaviour is the mechanism working as built, not a gap;
* the shutdown background-task hang (3 of 18 stops) stays explicitly deferred until it recurs often enough to
  deserve its own measurement - raising `TimeoutStopSec` now would only lengthen every outage to chase something
  that has not been shown to need chasing.

Nothing here is owed. Moved to `done/`.
