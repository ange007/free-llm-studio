---
id: rig-panel-2026-09-24-owner-permissions-only-a-chat-command-can-grant
project: free-llm-studio
source: audit
severity: major
evidence:
  - "`devtools-stacks/canvas-workspace/deny-db-reset.py` at 6467fc9 (archive: «fix: a room ends with a card the owner can open»): a destructive DB command is refused
    unless `/home/openhands/.openhands/allow-db-reset.json` holds an unexpired `until`. The refusal tells
    the agent: 'if he agrees - let him send `/dbreset` in Telegram'. The only writer of that file is
    `bridge.py`'s `/dbreset` handler (~14404). The panel has no equivalent, so a room that needs a DB reset
    is blocked, and it is told to ask for something the user cannot give."
  - "`/check` and the `a:checknow` button (`start_rig_check` -> `rig_check_now` -> ssh to 104 `rig-run` ->
    `rig-notify --to <chat>`) are the only on-demand rig check. Its answer goes to a chat."
  - "`/lang` sets the bridge's live language (`set_lang`). The panel's `default_lang` lands in `/etc/rig.conf`
    and reaches the bridge only through `rig-stack-env` -> `.env` -> container recreate."
  - "Per-room controls with no panel form: `/tier`, `/profile` (`p:`), `/tools`, `/project`, `/branch <name>` /
    `/branch master`, `/task`, `/clear`, `/next` (hand-over), `heavy:` hand-over."
acceptance: "From the panel alone, on a rig with no Telegram: (1) a DB-reset window can be opened for N
  minutes and closed again, writing the same `allow-db-reset.json`, and the room modal shows it open with
  its expiry; the hook's refusal text names the panel, not Telegram; (2) 'check the rig now' runs the same
  `rig-run` check and shows its report on the page (and in the notices inbox); (3) a room's tier or
  profile can be switched and the room's next call is proven to use it (see
  rig-canvas-2026-09-22-switch-llm-answers-200-and-does-nothing); (4) a room can be asked to hand over to
  a fresh conversation (`/next`). Each action is written to `actions.log` with its caller."
generated_by: claude-opus-5.5
proposed_on: 2026-09-24
priority: P2
estimate_h: 3
triage: "`dbreset` only in bridge/hook/config, no panel route; guard tells the agent to ask for /dbreset (2026-10-13)"
---

# Owner permissions only a chat command can grant

Some decisions belong to the owner and are meant to be deliberate. Today the only way to make them is to
type a command to the bot. Without Telegram, the DB-reset guard gives a room no way forward at all: it
tells the agent to ask the user for `/dbreset`, and the user has nowhere to send it.

## Shape

A "permissions and controls" block in the room modal of the dash (`/api/dash/task` / Rooms row), writing
through `POST /api/dash/room action=...`:

- `dbreset` with minutes (0 closes). The file is in the canvas's home, so the panel writes it through the
  same path the bridge uses (`/root/.openhands-canvas` on the host).
- `tier`, `profile`, `handover`.

A rig-wide "check now" button sits on the health block. The answer comes back to the page: the check takes
about 170 s, so the page polls for it.

Related: `docs/telegram-dependency-audit.md` (gap 6).
