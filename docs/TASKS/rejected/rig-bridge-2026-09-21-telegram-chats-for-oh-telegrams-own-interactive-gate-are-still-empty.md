---
id: rig-bridge-2026-09-21-telegram-chats-for-oh-telegrams-own-interactive-gate-are-still-empty
project: free-llm
source: measurement
severity: major
evidence:
  - "Measured 2026-09-21: on the devtools host (109), `/etc/litellm/.env` did not exist at all (only
    `/etc/litellm/bench.json` and `probe.json` were present). `rig-notify` defaults to that path
    (`ENV = os.environ.get(\"LITELLM_ENV\", \"/etc/litellm/.env\")`), so every devtools-host watchdog that
    calls it - `rig-idle-alarm`, `rig-autodispatch`, `rig-overseer`, `rig-mirror-drift`, `oh-provision`,
    `stack-update.sh`, and the new `shared-checkout-write-watch` - has never been able to reach a human,
    since whenever each was deployed."
  - "Fixed for alerting: `TG_BOT_TOKEN`/`TG_ALLOWED_CHATS` copied from the gateway's `/etc/litellm/.env`
    (104) into a new `/etc/litellm/.env` on 109, mode 600, values never printed. `rig-notify --self-test`
    on 109 now delivers to both configured chats - confirmed live, not assumed."
  - "NOT fixed, and deliberately not touched: `/opt/stacks/oh-telegram/.env` - the file the bridge
    container actually reads via `env_file: .env` in its compose stack - still has an empty
    `TG_ALLOWED_CHATS`. `bridge.py`'s own docstring: \"the agent runs with full access to the workspace
    and the LAN, so an unknown chat must never reach it. TG_ALLOWED_CHATS is required; an empty allowlist
    refuses everyone rather than defaulting to open.\" So the bridge's own interactive gate has been
    refusing every chat, this whole time, independent of the rig-notify gap above."
  - "Both files hold the same bot token (`TG_BOT_TOKEN`, confirmed by md5 of the value on both hosts,
    never printed) - so whatever chat ids the owner actually uses with this bot are valid in both places;
    only `oh-telegram/.env`'s copy of `TG_ALLOWED_CHATS` is empty."
  - "Editing `oh-telegram/.env` is not enough by itself: the compose file's own comment says its `.env`
    values are baked in at container create time (`env_file:`, not a live mount), so a value changed there
    does nothing until `docker compose up -d --force-recreate` (or equivalent) - which the same comment
    warns \"ends every conversation it is carrying.\""
acceptance: "The bridge's interactive Telegram gate accepts the owner's real chat(s), proven by sending it
  a message from an allowed chat and getting a real reply - not just rig-notify delivering an alert. The
  recreate is done at a moment with no room depending on an open bridge conversation, and that moment is
  the owner's call, not an agent's."
generated_by: measurement
proposed_on: 2026-09-21
---

# Two different Telegram gates, both empty, only one fixed today

The rig has two independent things gated by `TG_ALLOWED_CHATS`, in two different files, on two different
hosts, sharing one bot token:

1. **`rig-notify`'s alerting path** (any watchdog telling a human something happened) - reads
   `/etc/litellm/.env`. This one is fixed: the file did not exist on the devtools host, it now does, and a
   real self-test delivered to both configured chats.
2. **`oh-telegram/bridge.py`'s own access gate** (whether the interactive bot answers a chat at all) -
   reads `/opt/stacks/oh-telegram/.env`, a *different* file, baked into the container at create time. Its
   `TG_ALLOWED_CHATS` is still empty, and by the bridge's own documented behavior that means it refuses
   every chat - nobody currently gets an answer from it, regardless of who they are.

The two were never the same gap, and fixing the first did nothing for the second. The second needs the
same value written into the *other* file, and then the container recreated to pick it up - which is
explicitly costly (it ends every conversation the bridge is currently carrying) and is therefore left for
the owner to schedule rather than done as a side effect of an alerting fix.

## Closed 2026-10-13 (triage): obsolete

Reason: pairing replaced the allowlist: bridge.py:10431-10434, rigcore/notify.py:30; live state.json has 2 paired chats

Replaced by / see: pairing
