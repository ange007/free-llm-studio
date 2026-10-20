---
id: rig-bridge-33-a-chat-is-not-a-person
project: free-llm
source: owner-request
severity: major
depends_on: []
evidence:
  - "the bridge authorizes the room and never the sender. `allowed_chats()` (`bridge.py:324`) is consulted for typed input (`telegram_loop:12302`) and for buttons (`handle_callback:11751`), and in 13,144 lines there was not one read of the sender: `grep -c 'get(\"from\")' bridge.py` -> **0**, `grep -c from_user bridge.py` -> **0**"
  - "Telegram carries the sender on every update of both kinds for free - `message.from.id` and `callback_query.from.id` - so the identity was available at both gates and simply discarded"
  - "the consequence is that in a group every member holds every button. The enumerated callback set includes `mrg:`/`nomrg:` (merge), `revsub:` (dispatch a reviewer room), `ng:`/`nn:`/`np:` (dispatch), `ok:`/`no:` and `c:yes`/`c:no` (approve what an agent is waiting on), `drop:` (delete a conversation) and `a:stop`/`a:pause`/`a:resume` - none of which consulted the sender"
  - "`rig-model-28` names this as the hole its own proposal walks into: a button that spends 13 live provider calls per press, reachable by every member of an allowed group. Its design left the choice to the owner - accept it behind the cooldown, or add the first per-user gate in the bridge"
  - "after the change: 17/17 checks pass against the **real** `handle_callback` with `tg()`/`say()`/`handle()` stubbed - an unlisted sender is refused `a:stop` (`agent_control` never called) and allowed `a:cost`; a listed sender is allowed both; an update with no `from` at all is refused; and with `TG_ALLOWED_USERS` empty an unlisted sender is allowed `a:stop`, i.e. behaviour is byte-for-byte what it was before"
acceptance: "a member of an allowed chat who is not on `TG_ALLOWED_USERS` can still read state (`/cost`, `/diff`, `a:cost`, `a:diff`) and can still talk to the agent in prose, but is refused every action that spends quota, changes state or touches `main`, with a message naming why; a listed member is refused nothing; and an empty `TG_ALLOWED_USERS` leaves today's chat-level behaviour exactly as it was. Proven live by two presses from two different Telegram accounts in one allowed group."
generated_by: owner-request
---

# A chat is not a person

The bridge has always asked *where* an instruction came from and never *who* sent it. That was a
reasonable simplification while the only allowed chat was a private one with the owner in it. It stopped
being reasonable the moment an allowed chat became a group, because the whole authorization model
collapses to "is this room on the list" — and every member of the room inherits the room's rights.

`grep -c 'get("from")' bridge.py` returned **0**. The sender was on every update, for free, at both gates.

## What the exposure actually was

Both gates compare a chat id and nothing else:

* typed input — `telegram_loop:12302`, `if chat_id not in allowed_chats():`
* buttons — `handle_callback:11751`, `if str(chat_id) not in {str(c) for c in allowed_chats()}:`

Everything past those two lines was open to any member. That includes `mrg:` (merge), `revsub:` and
`ng:`/`nn:`/`np:` (dispatch a room, which spends provider quota), `ok:`/`no:` and `c:yes`/`c:no` (approve
an action an agent is blocked on), `drop:` (delete a conversation) and the whole `a:pause`/`a:resume`/
`a:stop` row. `a:cost` being open is harmless and is the only reason this never announced itself.

`rig-model-28` is what forced the decision rather than discovering the hole: its on-demand check spends
13 live provider calls per press, and its design explicitly left the owner two options — accept it behind
the cooldown, or build the first per-user gate in the bridge. This is that gate.

## What was built

`TG_ALLOWED_USERS`, parsed one line below `TG_ALLOWED_CHATS` and in exactly the same shape:
comma-separated numeric Telegram user ids. **Empty means the per-user gate is off** and authorization is
chat-level, precisely as before — which is what made this safe to land before anyone decided whom to put
in it.

The policy is one table (`OPEN_CALLBACKS` / `PRIVILEGED_COMMANDS`) rather than checks scattered down a
500-line handler, so it can be read in one place. The two surfaces take **opposite defaults**, on
purpose:

* **Buttons** are a closed, enumerated set. The table names the read-only ones (`a:diff`, `a:cost`,
  `a:profiles`, `a:back`) and everything else is privileged by default — so a button added later is gated
  until somebody deliberately opens it. That is the right way round for a security default, and it is
  what makes `rig-model-28`'s check button gated the moment it exists.
* **Typed input** is open-ended, and most of it is ordinary prose for the agent. Only the commands named
  in the table are gated; plain conversation stays open. Gating prose would turn a group into a
  single-user bot without protecting anything — the agent's own actions are what cost, and those are
  reached through the commands that *are* gated.

Two checks, each placed immediately after the chat check on its own surface, so the pair is read
together instead of hunted for.

## What was deliberately not built

No login, no roles, no per-user quota, no audit trail. The owner scoped this to "on the allowlist or
not" and it is exactly that. A future task that wants real identity rather than an allowlist needs its
own design; this is not a foundation to grow one on, and widening it quietly would be the wrong way to
get there.

## Evidence

`rig/bridge-user-auth.py` is the installer (idempotent, `ast.parse` before install, `.bak-user-auth`
beside the live file, `os.replace` after `fsync`). Verified by exercising the **real** `handle_callback`
with `tg()`, `say()`, `handle()` and `agent_control()` stubbed and a constructed update:

| sender | action | result |
|---|---|---|
| not listed | `a:cost` (read) | allowed — `handle("/cost")` ran |
| not listed | `a:stop` (state) | **refused** — `agent_control` never called |
| not listed | `a:retry` (not in the open table) | **refused** — default-deny holds |
| listed | `a:stop` | allowed — `agent_control("stop")` ran |
| listed | `a:cost` | allowed |
| no `from` at all | `a:stop` | **refused** |
| *allowlist empty* | `a:stop` from an unlisted sender | allowed — behaviour unchanged |

17/17 checks pass, including two that assert the wiring rather than the helpers: the message gate is
present inside `telegram_loop` and sits *before* the `handle()` call, and the callback gate sits *after*
the `allowed_chats()` check.

## Deployed 2026-09-13, and verified against the deployed file

The rig was down when this was written (`rig-host-32`: LXC 109, 104 and the host all completed a TCP
handshake on 22 and never sent an SSH banner, while VM 105 was unreachable outright). It came back, and:

1. `rig/bridge-user-auth.py` was run **against the live file**, not copied over it — which mattered: the
   live `bridge.py` was 13,149 lines against the repo's 13,144, carrying another agent's uncommitted
   5-line `conversation_id` guard. The anchor-based patch preserved it (13,149 + 91 = 13,240, and
   `grep -c 'no conversation_id: a real message'` still returns 1). A file copy would have deleted it.
2. `oh-telegram` restarted clean: banner at 23:16:55, `вебхук: слухаю порт 8099`, **0 tracebacks**.
3. The gate was then exercised **inside the running container, against `/app/bridge.py` itself**, with
   `tg()`/`say()`/`handle()`/`agent_control()` stubbed: **8/8**, including unlisted+read allowed,
   unlisted+state refused with `agent_control` never called, listed+state allowed, and the message gate
   proven to sit before `handle()`.

## What is still owed

`TG_ALLOWED_USERS` is **empty on 109**, which by design means the gate is inert and nothing observable
has changed yet. Populating it decides who can operate the bot, so it is the owner's call, not one to
make unilaterally in passing.

So the acceptance's last clause — two presses from two different Telegram accounts in one allowed group —
is **not** closed. Everything it depends on is in place and proven; what remains is the decision about
whose ids go in the list, and one pair of presses afterwards.

Worth knowing when that decision is made: the allowed chats on 109 are `-1004363991898` (the group) and
`119390833` (a private chat, so that id is already a user id).

## Decided, 2026-09-13

The owner's call: `TG_ALLOWED_USERS` stays empty on purpose - anyone in an allowed chat may act, same as
before this task landed. The gate exists, is proven, and is left inert deliberately rather than by oversight;
populating it later is a one-line change in the panel, not a re-open of this task. Closed.
