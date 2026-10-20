---
id: rig-panel-2026-09-24-nine-scripts-send-to-telegram-past-the-one-channel
project: free-llm
source: audit
severity: major
depends_on:
  - rig-panel-2026-09-24-an-alert-with-no-telegram-reaches-nobody-and-leaves-no-trace
evidence:
  - "Own `api.telegram.org/.../sendMessage` code, not `rig-notify`, at 6467fc9 (archive: «fix: a room ends with a card the owner can open»): `host-scripts/model-watch-notify`,
    `canvas-lane-follow`, `room-outcome-audit`, `sk-worktree-rooms`, `rig-overseer`, `site-watch`,
    `oh-conversation-monitor`, `litellm/litellm-unpin`, and the fallbacks in `stack-update.sh` and
    `rig-update notify()`. Four of them carry a copy-pasted `tell()`/`notify_platform()`/`to_ntfy()`."
  - "Each resolves its chat differently: `TG_ALLOWED_CHATS[0]`, else the first key of `state.json`
    `bindings`, else the first `paired` group. review-server's own comment (MESSENGER section) records this
    as 'how the first notices went to nobody in particular'."
  - "The panel's messenger settings (`platform` telegram|ntfy|none, `notify_models|holds|rooms`) are read by
    model-watch-notify, canvas-lane-follow, room-outcome-audit, sk-worktree-rooms and rig-overseer only.
    `sk-worktree-rooms` reads `notify_worktrees`, which the settings page has no switch for.
    `rig-overseer` treats `platform=ntfy` as 'printing only'. `rig-notify` and its 21 callers read none of
    it. The default `platform` is `telegram`."
  - "With no Telegram each of them prints 'Telegram is not configured - printing only' (or nothing:
    `site-watch`, `oh-conversation-monitor`), into a journal nobody reads."
  - "`MESSENGER_READERS` says `canvas-watch` reads `TG_BOT_TOKEN`. `canvas-watch` sends nothing."
acceptance: "`grep -rn 'api.telegram.org' devtools-stacks --include=* | grep -v bridge.py | grep -v
  litellm/rig-notify | grep -v review-server` returns nothing: every script listed above sends through
  `rig-notify` (with a `--kind`/title the inbox can group by), so its messages land in the notices inbox.
  `rig-notify` honours the panel's `platform` and `notify_<event>` for the Telegram/ntfy leg, never for the
  inbox. The settings page lists every event a script actually checks, and nothing else. The panel's
  default `platform` on a rig with no bot token reads 'inbox only', not 'telegram'. `MESSENGER_READERS` is
  true."
generated_by: claude-opus-5.5
proposed_on: 2026-09-24
closed_on: 2026-09-24
---

# Nine scripts send to Telegram past the one channel

`rig-notify` was meant to be the channel every guard funnels through. In practice there are ten Telegram
clients on this rig with four ways of choosing a chat. The panel's messenger settings reach five of them.
Once the notices inbox exists, anything that does not go through `rig-notify` stays invisible without
Telegram.

## Shape

- Replace each script's `tell()` with `rig-notify --kind <script>/<event> "<text>"` (add `--kind` to rig-notify:
  an explicit grouping key that wins over `kind_of()`). On 109, `LITELLM_ENV` already points at the bridge's
  `.env` for `stack-update`; do the same for all of them, or give 109 its own `/etc/litellm/.env` (it has
  one since 2026-09-21).
- Move the `platform` / `notify_<event>` read into `rig-notify`, once, and delete the copies.
- The settings page: add the switches that have readers (`worktrees`, `overseer`, `updates`, ...), derived
  from the scripts' own event names. Show 'inbox only' as the no-token state.

Related: `docs/telegram-dependency-audit.md` (gap 5).

## Outcome (2026-09-24, done)

- All nine now send through `rig-notify` with `--source` and a category: model-watch-notify (models),
  canvas-lane-follow (holds), room-outcome-audit (rooms), sk-worktree-rooms (worktrees), rig-overseer
  (overseer), site-watch (sites), oh-conversation-monitor (rooms), litellm-unpin (routing) and stack-update.sh
  (updates). A tenth sender turned up on the hypervisor and is routed the same way: `rig-gateway-watch`
  posted to every paired chat by itself, and now goes through rig-notify in CT 109 as `critical`. Every
  copied `tell()`/`notify_platform()`/`to_ntfy()`/chat-choice block is gone. Each script keeps what it
  used to send: Markdown with a plain resend (`--markdown`), rig-overseer's multi-part plain report
  (rig-notify splits long text on line boundaries and returns the message ids with `--json`), and the ntfy
  post the site-watch, conversation-monitor and stack-update callers always made (`--ntfy`, `--tags`).
  `--no-hold`, because each of these scripts already decides when to repeat itself. rig-update's calls say
  `--source rig-update`.
- One channel, one set of switches. rig-notify reads the panel's settings on EVERY host: its own file on
  109, and elsewhere the copy litellm-usage-push carries every 15 minutes. `platform`: telegram, ntfy or
  none (= panel only). `notify_<category>` for models, holds, rooms, reviews, worktrees, overseer, sites,
  updates, routing, infra and security. A muted notice is still recorded, with `telegram: muted`.
- One destination (owner, same day): TG_ALLOWED_CHATS is who may talk to the bot. Sending to all of its
  entries delivered every alert twice. The destination is now the panel's `notify_chat` (a chat or a topic),
  else the group, else the first entry.
- Quiet hours are a panel setting too (`quiet_hours`, default off, `quiet_from`/`quiet_to` in Europe/Kyiv,
  `quiet_mute_all`). Critical notices still go through.
- The settings page lists exactly the categories rig-notify checks, plus the destination and the quiet
  hours. `none` reads "panel only", and it is the default when there is no bot token. MESSENGER_READERS
  and the per-field `reads` name rig-notify and its callers. canvas-watch is gone from that list, because
  it sends nothing.

Proof:

- `grep -rn 'api.telegram.org' devtools-stacks | grep -v bridge.py | grep -v litellm/rig-notify | grep -v
  review-server` returns nothing (exit 1).
- The harness `t-nine` on 109 called each script's own send function against the installed rig-notify,
  twice: once with Telegram switched off for the call and once with no Telegram configured. Each of the
  nine produced a notice row with its own `source`, `kind` and category, and an `off` or `not-configured`
  outcome. stack-update.sh's `tell()` was sourced and gave the same result.
- Muted category: a `models` notice on the gateway, with the owner's `notify_models: false` carried to
  it, was recorded `muted` and sent nothing.
- Exactly one message: one gateway notice returned one message id, to "the group in TG_ALLOWED_CHATS (1 of
  2 entries)".
- A critical notice inside quiet hours was sent at once. Two warnings were queued and went out as one
  digest, "in 1 Telegram message(s)".

- The bridge (`rig/.the-bridge-speaks-through-the-one-gate.py`, once the card agent had finished with
  bridge.py). Its owner-facing messages obey the same settings: the cards, the notes under them, verdicts,
  merge outcomes, nudges, and anything goal-watch.py sends.
  - They are gated in its `tg()`: `reviews` for cards and notes, `rooms` for the rest, plus `routing` and
    `security`. A muted category is not sent. Inside quiet hours they are held and go out in one digest.
  - Every gated message is recorded in `/data/notices-bridge.jsonl`, which the panel reads.
  - Replies to the owner's own command are never gated. A room's conversation relay is not held; inside
    quiet hours it is only sent silently.
  - review-server copies settings.json into the bridge's `/data` on every save, and the carrier repeats
    the copy every 15 minutes.
  - A room with no topic now gets its own forum topic, named after the task, instead of writing into the
    group's General. A chat that is not a forum falls back to the notify destination.
  - Proven in the container on the installed code with pilot cards (cid `pilot-gate-*`, not a canvas
    room, so no agent run was spent). Inside quiet hours the card was held: its record was written, it
    got no Telegram message id, it was recorded `queued` as `reviews`/`bridge:send_card`, and no topic was
    made. After the window, one digest carried it in 1 Telegram message. With quiet hours off, a room with
    no topic got its own topic, named after the task, and its card was sent into that topic. Unit checks:
    a reply in the telegram_loop thread is not gated inside quiet hours, the relay is sent silently, and a
    muted card answers ok and is recorded `muted`. The pilot topic and the pilot card records were then
    deleted.
  - Not proven: a real `/command` reply typed by the owner. The bridge process itself picks up the gate
    only after `docker restart oh-telegram`, because a single-file bind mount keeps the old inode.
    `rig-notices-restart-when-idle` on 109 does that restart the first time no room runs.

