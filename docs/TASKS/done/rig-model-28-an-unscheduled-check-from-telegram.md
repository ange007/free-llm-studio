---
id: rig-model-28-an-unscheduled-check-from-telegram
project: free-llm
source: owner-request
severity: minor
evidence:
  - "the owner asked for a «позапланова перевірка» button after `rig-model-26`: OpenCode was reported as `Insufficient balance` and the only way to learn otherwise was to log into 104 and run the checks by hand"
  - "the check that would have caught `rig-model-26` is `provider-state`, not `llm-verify`: on 2026-09-12 `rig-model-24` proved all 13 lanes green while `/etc/litellm/providers-state.json` already carried `opencode: state=failing, HTTP 401 - Insufficient balance` - and it had carried it since 2026-09-10"
  - "`llm-verify` costs 13 live provider calls and took 166 s of measured lane time on 2026-09-13 (7.4 3.0 4.3 1.0 6.4 7.0 11.7 6.5 13.7 1.3 4.4 12.6 87.0), so it cannot answer inside a Telegram callback: `handle_callback` must ack within ~15 s (bridge.py:11601-11609)"
  - "the bridge cannot reach LXC 104 today: host commands go through `sk_call` to `SK_MCP_URL` (bridge.py:7452, 7482-7534) and that key's forced command is `sk-run`, whose whitelist is derived from app source under `/opt/data/cloud/mega/Domains` - the gateway is not in it"
  - "there is no shared filesystem either: 104 has no `/mnt/mega`, and no `model-watch-notify` is installed on it"
  - "104 does already push to Telegram unaided: `/usr/local/bin/rig-notify` reads `TG_BOT_TOKEN` from `/etc/litellm/.env` and posts straight to the Bot API"
  - "`rig-notify --to CHAT[:THREAD]` exists, is repeatable and comma-separated, and beats `TG_TEST_CHATS` which beats `TG_ALLOWED_CHATS` (rig-notify:194-213, 232-236) - and **no caller in the repo passes it**"
  - "the bridge has no per-user authorization: the only gate is `str(chat_id) not in allowed_chats()` (bridge.py:11623-11628), so any member of an allowed group chat can press any button"
  - "the bridge has no general press-lock; what exists is per-offer and one-shot - `clear_retry()` before `send_message` (bridge.py:12034-12037, \"take the button away first: a second tap would run the task twice\") and `revsub:`'s `toast(\"Рев'ювер уже працює\")` (11769-11775)"
acceptance: "pressing the button in an allowed chat produces a report in that same chat within ~3 minutes naming each lane's verdict and each provider's state; a second press inside the cooldown is refused with the time remaining and makes no provider call; two presses can never run two checks at once; and a check that would have been triggered by the scheduled timer anyway is not run twice"
generated_by: owner-request
---

# A check the owner can ask for, without logging into the gateway

**Not built. `bridge.py` was being edited by another agent when this was written, and this is a design to
build against, not a change.**

`rig-model-26` is the case for it. OpenCode was reported as `Insufficient balance` for three days; the
account was fine the whole time; and the only way to find that out was to open a shell on 104. The owner's
question - "can I just ask it to check now?" - is a fair one.

## The thing this must get right

The obvious design is "a button that runs `llm-verify`". That button would not have caught `rig-model-26`.

On 2026-09-12 `rig-model-24` recorded all 13 lanes green. On the same file, on the same day,
`providers-state.json` said `opencode: state=failing, HTTP 401 - Insufficient balance`, and had said so
since 2026-09-10. **`llm-verify` was green through the entire life of the bug**, because the lanes were
genuinely serving - the false verdict was sitting one layer back, in the provider table, armed at 21
deployments and masked by an accident (`enabled |= paid_providers`).

So an on-demand check has to report **two** things or it is theatre:

| what | command | what it catches |
|---|---|---|
| do the lanes answer | `llm-verify` | a lane that 500s, like `rig-model-24` |
| what does the rig believe about each provider | `provider-state` | a false verdict, like `rig-model-26` |

`model-watch --always` is the third candidate and is the wrong tool here: it is the daily tier check and it
writes a report for a consumer to decide about (`model-watch:250-251`). Its `--always` flag marks the report
so a consumer speaks even when nothing is wrong - useful, but it answers "is each tier on its own primary",
not "is anything lying to me". Worth adding as a second button later; not the first one.

## Why it cannot be "the bridge runs the command"

The bridge is in a container. Host work goes through `sk_call(tool, args)` to `SK_MCP_URL`
(bridge.py:7452, 7482-7534), and the key behind that reaches the **app host**: `sk-run` is a forced command
whose whitelist is derived from application source under `/opt/data/cloud/mega/Domains`. The gateway has no
such directory and is deliberately out of reach - the same sentence in `sk-run` that keeps traefik and
rclone out keeps LXC 104 out.

There is no shared filesystem to leave a request on either: 104 has no `/mnt/mega`.

And 104 cannot poll Telegram itself. `getUpdates` is exclusive per bot token; a second poller would steal
updates from the bridge. That option is closed, not merely awkward.

What 104 *can* do, today, with nothing added: **talk to Telegram outbound.** `rig-notify` reads
`TG_BOT_TOKEN` from `/etc/litellm/.env` and posts straight to the Bot API. That asymmetry - the bridge
cannot pull, but the gateway can push - is the shape of the design.

## The design

**1. A forced command on 104, mirroring `sk-run`.**

`sk-run` is this rig's proven answer to "let something remote run exactly N commands and nothing else":
installed as a forced command in `authorized_keys`, the request arrives in `SSH_ORIGINAL_COMMAND`, never
reaches a shell, and anything off the whitelist is refused. Copy that, do not invent a second mechanism.

```
rig-run check-now [--to CHAT[:THREAD]]     the only verb; nothing else is accepted
```

The whitelist is one entry. A new key is generated for this and this only; it is not the `serverkit-mcp`
key and it is not root's. The key lives in the bridge's environment the way `SK_MCP_URL` does.

**2. The button acks, then lets go.**

166 s of measured lane time means the check cannot answer inside a callback, which expires in about 15 s.
So the branch in `handle_callback` follows the established shape and nothing more:

```
a:checknow  →  ack()                                       (bridge.py:11601-11609)
            →  editMessageReplyMarkup  inline_keyboard: []  (the 11632 pattern - one shot)
            →  toast("Перевірка запущена, звіт прийде сюди")
            →  fire the ssh call in a daemon thread, do not wait
```

It belongs **above line 12012**, the `if not b:` binding guard - this is a rig-wide check and must work on a
topic bound to nothing, exactly as the comment at 11950-11951 already reasons about `ng:`/`nn:`.

Add it to `kb_actions()` (bridge.py:6199) beside `a:cost`, and register a `/check` command in `COMMANDS`
(2892) that calls the same code - the bridge's own rule, stated at 11893: *"Two implementations of one
action would sooner or later diverge."*

**3. The report comes back by the door that already exists.**

`rig-run check-now --to <chat>:<thread>` runs the two checks on 104 and hands the summary to
`rig-notify --to`, which puts it in the chat that asked. This is what `--to` was built for and it has no
caller yet (`rig-notify:194-213`). The bridge holds no connection open, and if the bridge restarts
mid-check the report still arrives.

Pass `--urgent` so the answer is never swallowed: `rig-notify` holds a repeated *kind* until it has seen it
three times in six hours (`hold_kind`, lines 121-155), and a check the owner explicitly asked for must not
be deduplicated into silence. This is the one place `--urgent` is clearly correct.

Report shape - short enough for one message, `TG_LIMIT` is 3900 (bridge.py:105):

```
Позапланова перевірка · 00:41 · 174 s
lanes    13/13 ok
providers  opencode working · google working · nvidia_nim working
           cerebras FAILING  HTTP 404 - Model does not exist or you do not...
verdict  1 provider failing, all lanes answering
```

Only rows that are `failing` get their `last_error` printed; `working`/`not_added` collapse to counts.
`not_added` providers are not news and must not be listed - there are 30 of them.

## How it avoids becoming a way to hammer providers

This button spends real quota: 13 live calls for `llm-verify`, plus one probe per keyless-but-configured
provider in `provider-state`. Three separate limits, all on 104, because 104 is the thing being protected
and the bridge is not the only possible caller:

1. **A lock, not a queue.** `flock` on `/var/lib/rig-check/lock`, non-blocking. A second press while a
   check is running is answered "перевірка вже виконується, звіт буде" and makes no call. This is
   `revsub:`'s `"Рев'ювер уже працює"` (bridge.py:11769-11775) moved to the host, where it belongs -
   the bridge is not the only door.
2. **A cooldown with a spoken remainder.** `/var/lib/rig-check/last-run`, minimum 10 minutes. Inside it,
   the answer is "перевіряли 3 хв тому, ось той звіт" **with the previous report**, not a refusal. A
   refusal invites a second press; an answer does not. 10 minutes is proposed because the scheduled
   checks already run on that order (`model-health`, `model-refusals` and `litellm-snapshot` are all on
   10-minute timers) - an on-demand check should not be able to more than double the provider load.
3. **Deference to the timer.** If a scheduled check finished inside the cooldown, return its report
   rather than running again. The owner wants an answer, not a fresh burn.

The keyboard removal in step 2 of the design is a fourth, weaker guard and should not be relied on: it
stops the double-tap, not the determined presser.

## The authorization hole this walks into

The bridge checks the **chat**, never the user (bridge.py:11623-11628; there is no `from_user` check
anywhere in 13,019 lines). Every member of an allowed group chat can press every button today. For
`a:cost` that is harmless. For a button that spends provider quota it is worth a deliberate decision, and
the decision belongs to the owner:

* accept it - the cooldown caps the damage at one check per 10 minutes regardless of who presses, or
* add a `TG_ADMIN_USERS` check on this branch only, which is a handful of lines and the first per-user
  gate in the bridge.

The cooldown is what makes option one defensible, which is why it is in the design rather than an extra.

## What is not in scope

* **`model-watch --always` as a second button.** Reasonable later; different question, and it prunes and
  writes, where the two checks above only read.
* **Making `llm-verify` cheaper.** 87 s of the 166 is `smart-reserve` alone. Worth its own measurement,
  and it would make this button better, but it is not a prerequisite.
* **Any change to `bridge.py` now.** It is 13,019 lines in one file and was under another agent's hand
  when this was written. The 104 side - `rig-run`, the lock, the cooldown, the report - has no such
  conflict and can be built and proved first, driven by `rig-notify --to` from a shell. Then the button is
  ten lines in `handle_callback` against something already known to work.

## Closed 2026-09-13 — built as designed, proven end to end

Built exactly to the design above; nothing was redesigned. The one thing the design could not know is in
"What had to change that the design did not predict", below.

**The two-command point held, and the live run demonstrated it.** The first real press reported:

```
Позапланова перевірка · 03:07 · 76 s
lanes      13/13 ok
providers
  working  8
  FAILING  cerebras       HTTP 404 - Model does not exist or you do not have access to it.
verdict    1 provider(s) failing, 0 lane(s) not answering
```

`llm-verify` said **13/13 green** while `provider-state` said **cerebras is failing**. That is
`rig-model-26`'s shape reproduced live on the first press: a button that ran only `llm-verify` would have
answered "all green" and been wrong. 76 s, so well inside the ~3 minute acceptance.

### The mechanism, as installed

* `rig-run` on 104 (`/usr/local/bin/rig-run`, 0755 root) — one verb, `check-now [--to CHAT[:THREAD]]`,
  mirroring `sk-run`'s shape rather than inventing a second mechanism.
* A **dedicated** ed25519 key, generated for this and nothing else, private half at
  `/opt/stacks/oh-telegram/data/keys/rig-check` (0600, `/data/keys/rig-check` inside the container),
  public half in 104's `/root/.ssh/authorized_keys` as
  `restrict,command="/usr/local/bin/rig-run" …`. It is not the `serverkit-mcp` key and not root's.
* `a:checknow` in `kb_actions()` and `/check` in `COMMANDS`, both calling one `start_rig_check()`, placed
  **above** the `if not b:` binding guard so it works in a topic bound to nothing.

### Proven live

| what the design required | measured |
|---|---|
| the callback acks and lets go (~15 s expiry) | `handle_callback` returned in **0.53 s** |
| the check runs both commands | 13 lanes + the provider table, 76 s |
| the report comes back by `rig-notify --to` | delivered, `sent as -1004363991898/10975`, rc=0 |
| a second press inside the cooldown returns the previous report, no provider call | `cached (195s old, cooldown 600s)` |
| two presses can never run two checks at once | `flock`: overlapping presses gave `ok` + `busy`, exactly one `llm-verify` ran |
| the key can do nothing else | `whoami; cat /etc/shadow` → `DENIED: metacharacters not allowed` (rc 2); `model-watch --always` → `DENIED: unknown verb` (rc 2) |
| only failing providers print an error | `working` collapsed to a count; `not_added` never listed |

### What had to change that the design did not predict

The bridge container had **no ssh client** — `python:3.12-slim` ships none, and the design assumed the
call could be made. `openssh-client` is now installed in `devtools-stacks/oh-telegram/Dockerfile` (one
`apt-get` layer, commented with the single caller that needs it) and the image was rebuilt. This is the
only deviation.

### Authorization — the hole the design flagged is closed

The design left the owner a choice: accept that any member of an allowed group can spend the quota, or
add the first per-user gate. The gate was built — `rig-bridge-33` — and this button is behind it:
`/check` is in `PRIVILEGED_COMMANDS` and `a:checknow` is deliberately **absent** from `OPEN_CALLBACKS`,
so it is privileged by default. Verified: an unlisted presser is refused and **no ssh call is made at
all**, so no provider quota is spent.

`TG_ALLOWED_USERS` is still **empty** on 109, which by design leaves the gate inert. Until the owner
populates it the cooldown is what caps the damage, exactly as the design said. That decision is recorded
as the outstanding step in `rig-bridge-33`.
