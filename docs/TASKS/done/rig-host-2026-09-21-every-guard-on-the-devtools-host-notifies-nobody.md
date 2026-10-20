---
id: rig-host-2026-09-21-every-guard-on-the-devtools-host-notifies-nobody
project: free-llm
source: measurement
severity: major
evidence:
  - "`rig-notify` reads its two values from `LITELLM_ENV`, default `/etc/litellm/.env`. On the devtools
    host (192.168.1.232) that file does not exist: `/etc/litellm/` holds `bench.json` and `probe.json`
    and nothing else. Every call from that machine therefore takes the `not token or not chats` branch
    and returns 1 without contacting anything."
  - "The credentials that do exist on that host are in `/opt/stacks/oh-telegram/.env`: `TG_BOT_TOKEN` is
    present (46 characters) and `TG_ALLOWED_CHATS` is present but **zero-length**. The same two values
    are baked into the `oh-telegram` container's environment with the same lengths. So even pointing
    `LITELLM_ENV` at that file leaves `rig-notify` with a token and no destination."
  - "Proven, without sending anything to a person: `LITELLM_ENV=/opt/stacks/oh-telegram/.env rig-notify
    --urgent --to 1 \"...\"` answers `1  not delivered: HTTP 400 Bad Request: chat not found` and then
    `nobody was told (1 chat(s) tried)`. The token is valid and the call path works end to end - there is
    simply nowhere configured to send it."
  - "`rig-idle-alarm.timer` and `model-watch-notify.timer` are both `enabled` on that host and both
    report exclusively through `rig-notify`. `rig-idle-alarm`'s whole purpose is to speak on the day
    every other source has gone quiet; it cannot."
  - "Found while building `shared-checkout-write-watch` (rig-canvas-2026-09-21, shared checkout writes),
    which had two true findings to report on its first live run - a room's writes sitting in the `vicus`
    checkout the site is served from, and a second case in `libs/@foundation` - and reported neither to
    anybody. The journal was the only place either appeared."
acceptance: "`rig-notify --self-test` from the devtools host reaches a chat, and the exit code is 0.
  Proven by the self-test's own `delivered` line and by the message arriving. Then re-run
  `shared-checkout-write-watch` with its state file removed and show its report arriving in the same
  chat."
generated_by: measurement
proposed_on: 2026-09-21
---

# Every guard on the devtools host is talking to itself

`rig-notify` exists because "a silent guard is no guard" — its own docstring says so, and it carries a
`--self-test` for exactly this failure. On the devtools host it has been in that failure state, and
nothing checks.

Two independent reasons, either of which alone is enough:

1. **The env path is the other machine's.** `/etc/litellm/.env` is where the gateway (LXC 104) keeps its
   configuration. The devtools host has no such file. `env_value()` swallows the `OSError` and returns
   `""`, so the failure reads as "the token is empty" rather than "that file is not here".
2. **There is no destination.** `TG_ALLOWED_CHATS` is empty everywhere on that host. Whatever fills it
   for the bridge, it is not this file.

The second is the one that matters, because fixing only the first produces a guard that looks configured
and still tells nobody.

What makes this expensive rather than merely untidy: the guards that depend on it are precisely the ones
that speak rarely. A guard that fires every hour would have been noticed dead within a day. `rig-idle-
alarm` is meant to fire after twenty-four hours of silence — you find out it is broken on the day you
needed it, which is the day the rig has already been idle for a week (2026-09-16, five days, nobody
said a word; that is the measurement `rig-idle-alarm` itself was written from).

Worth doing together with this:

- a periodic `rig-notify --self-test`, or a counter the panel shows, so "nobody could be told" is itself
  something that gets told;
- one place the destination is configured, rather than each guard's own guess at an env path. `/etc/rig.
  conf` already exists for "what makes this rig different from another one just like it" and is read
  from both bash and python.

## Done 2026-09-21

Fixed independently the same day, minutes after this was filed - found by hand while checking this
agent's own report rather than from this file (the two were written in parallel). `/etc/litellm/.env`
did not exist on 109 at all; created it there (mode 600) with `TG_BOT_TOKEN`/`TG_ALLOWED_CHATS` copied
from the gateway's real file (values never printed, only their md5 compared to confirm the same bot
token). Proven live: `rig-notify --self-test` on the devtools host now delivers to both configured chats
(`119390833` and the group chat) - not reasoned about, actually delivered.

**Not done**, and deliberately: `oh-telegram/.env` - the bridge container's own, separate `env_file` -
still has an empty `TG_ALLOWED_CHATS`, so the bridge's own interactive chat gate still refuses every chat
per its own documented behavior. That is a different file serving a different purpose (the bridge reads
its own, not `/etc/litellm/.env`), and fixing it needs a container recreate that ends every conversation
the bridge is carrying - filed separately as
`rig-bridge-2026-09-21-telegram-chats-for-oh-telegrams-own-interactive-gate-are-still-empty.md`, left for
the owner to schedule rather than done as a side effect here.

The two "worth doing together" suggestions above (a periodic self-test, one shared config location) were
not built - this fix was the narrow one: make the existing channel work, not redesign how it is
configured.
