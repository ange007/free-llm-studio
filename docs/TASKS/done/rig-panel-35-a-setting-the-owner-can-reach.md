---
id: rig-panel-35-a-setting-the-owner-can-reach
project: free-llm
source: owner-request
severity: major
depends_on: [rig-bridge-33-a-chat-is-not-a-person, rig-i18n-28-a-language-nobody-chose]
evidence:
  - "**`.env` cannot carry a setting to a running bridge, and this is the whole design.**
    `compose.yaml:7` passes the file with `env_file: .env`, which docker resolves into the container's
    environment **when the container is created**; the file itself is not in `volumes:` (`compose.yaml:44-56`
    lists `./data:/data`, `/root/.openhands-canvas:/canvas`, `./bridge.py:/app/bridge.py:ro`,
    `/root/oh-subagents`, `/root/canvas-workspace/hooks.json` - and no `.env`). So a panel that wrote
    `TG_ALLOWED_USERS` into `.env` would reach the running process **never**: `docker compose restart`
    restarts the same container with the same environment, and only `up -d --force-recreate` would work -
    which ends every conversation the bridge is carrying. `./data:/data` **is** a volume and is already how
    the panel and the bridge share `state.json`, so the list goes in `data/allowed-users.json`."
  - "the bridge read it once and kept it: `bridge.py:100` `ALLOWED_USERS = {u.strip() for u in
    os.environ.get(\"TG_ALLOWED_USERS\", \"\").split(\",\") if u.strip()}` at module scope, and
    `allowed_users()` (`bridge.py:343`) was `return ALLOWED_USERS`. `allowed_users()` now reads
    `ALLOWED_USERS_FILE` with an mtime cache - one `stat` per privileged action, a parse only when the file
    moves - and falls back to `ALLOWED_USERS` when the file is absent."
  - "**21/21 checks pass against the real `allowed_users()`/`actor_may()` in the running container**, on the
    real patched `/app/bridge.py`, with `ALLOWED_USERS_FILE` pointed at a throwaway path so the live gate was
    never armed during the test. Covered: no file -> env is the answer and the gate is inert; a write is
    picked up with nothing restarted; listed/unlisted against `a:stop` (state), `a:cost` (read, open),
    `a:retry` (not in the open table, so default-deny holds), an update with no `from` at all; typed
    `/new` and the group form `/stop@thebot` gated while ordinary prose stays open; a **second** write
    picked up by the same process; an empty list read as the operator turning the gate off; a truncated
    file keeping the last good answer rather than dropping the gate."
  - "**the round trip was driven through the real page in a real browser**, not asserted. At
    `https://192.168.1.232:8100/settings` the field `Кому дозволено діяти` was filled with
    `100000001, 100000002` and saved; the page answered `who may act: 2 listed, in effect from the next
    message` and redrew the field from the file. Then, on the host: `data/allowed-users.json` exists 0644
    with those two ids; `docker exec oh-telegram cat /data/allowed-users.json` shows the same bytes, so the
    path the panel writes is the path the bridge reads; and the **real** `allowed_users()` in that container,
    on its own default path with no override, returned `['100000001', '100000002']`, refused an unlisted
    sender `a:stop` and allowed a listed one. Nothing was restarted between the save and that read."
  - "cleared again from the same field: the file became `{\"users\": []}` and the container's
    `allowed_users()` returned `[]` with `a:stop` open to anybody - today's behaviour exactly. The file was
    then **deleted**, so the rig is in the state it was in before this task: the list is empty and populating
    it is still the owner's call, which is what `rig-bridge-33` left open on purpose."
  - "**`DEFAULT_LANG` now has a reader.** `rig-i18n-28` measured that `bootstrap.sh:238` writes it, three
    documents describe it, and `grep -rn DEFAULT_LANG` finds no code that reads it - so
    `TROUBLESHOOTING.md:23` tells the owner to change a value that cannot change anything. The reader added
    here is `brief_language()` in `review-server`, joined to the brief in `dispatch_task()`:
    `brief = DISPATCH_BRIEF % {...} + brief_language()`, appended **after** the %-substitution so a `%` in
    the value cannot take the dispatch down."
  - "proven by importing the live `/usr/local/bin/review-server` (it has a `__main__` guard, so nothing is
    served) and calling the real function against the real `/etc/rig.conf`. With `DEFAULT_LANG=en` the brief
    ends: `Language: write the task file and your report in en. That is this rig's default, and it applies
    here because nobody has written into this room. If a person does write here, answer in the language they
    used - theirs wins over this.` With the value empty, the same call returns `''` and the brief says nothing
    about language at all."
  - "**the `/etc/rig.conf` round trip is byte-exact.** md5 before the exercise
    `00dbc7fc2b4bea60614aaa36cedd5cb3`; set to `en` from the page (the page answered `default_lang →
    збережено` and redrew showing `en`); set back to `uk` from the page; md5 after
    `00dbc7fc2b4bea60614aaa36cedd5cb3`. Every comment and both other keys (`PROJECTS_ROOT`, `KIT_DIR`)
    survived each write - `rig_conf_write` refuses outright if any key that was present would be lost, the
    same guard `env_set` already had - and `/etc/rig.conf.bak-panel` was kept beside it."
  - "no secret was added to the page and none can be read back from it. `/api/dash/settings` was queried
    directly: `values` carries no `token` key at all and `secrets` is `{'token': {'present': True, 'len': 46}}`
    - presence and a length, never a value. The one new value that does travel outbound is the list of
    Telegram user ids, which is a list of names and not a credential; `allowed-users.json` is 0644 for the
    same reason, because the bridge runs as another uid in its container and has to read it."
  - "the panel was serving a **stale** build. `/usr/local/bin/review-server` was 6343 lines against the
    repo's 6411, missing the `rigconf` import and `canvas_session_key()`. It was a strict subset, not a fork:
    `diff` gave 71 mirror-only lines and exactly 3 live-only lines, all three superseded versions of lines
    the repo replaces (`LITELLM = os.environ.get(...)`, `MIRROR = os.environ.get(...)`, one continuation).
    `oh-provision:132-137` installs `$MIRROR/host-scripts/*` into `/usr/local/bin`, so this was simply an
    un-run provision, and the committed build plus this change was installed - which also means what was
    verified in the browser is what is committed, rather than a third thing existing only on that host."
  - "after both installs: `review-server` active with 0 errors in its journal, `/`, `/dash`, `/providers`,
    `/settings`, `/api/dash/settings` and `/api/dash/tasks` all answer 200, and the only browser console
    error on the settings page is a pre-existing `404 /favicon.ico`. `oh-telegram` restarted clean - banner
    at 04:24:56, `вебхук: слухаю порт 8099`, **0 tracebacks**, `RestartCount=0`."
acceptance: "The owner can see and set the Telegram per-user allowlist from the panel, and the value reaches
  the running bridge without a restart. Proven by driving the real page: a save wrote
  `data/allowed-users.json`, the running container read the same bytes at `/data/allowed-users.json`, and the
  real `allowed_users()` in that container returned the ids and refused an unlisted sender a privileged
  action - with nothing restarted in between. Clearing the field restores today's behaviour exactly.
  `DEFAULT_LANG` is settable from the same page and is read: with a value set, a panel-dispatched brief
  carries a line naming it and stating that a person's own language wins; with it empty the brief says
  nothing about language. `/etc/rig.conf` survives the round trip byte-for-byte (md5 identical before and
  after), and no secret is displayed anywhere on the page."
generated_by: owner-request
---

# A setting the owner can reach

The owner asked for one specific thing and one open-ended thing: put the Telegram-id setting in the panel,
*"і може ще чогось не вистачає"*.

## The specific one

`rig-bridge-33` built the per-user gate and deliberately left `TG_ALLOWED_USERS` empty, because whose ids go
in it decides who can operate the bot. That decision is the owner's, and they wanted to make it without an
ssh session. Everything below the surface of that request turned out to be the interesting part.

**The obvious implementation does not work.** The panel already has a `where: "bridge"` write path - it is how
the bot token and the pinned chat are written - and it writes `/opt/stacks/oh-telegram/.env`. Putting the
allowlist there would have rendered a field, saved without error, and changed nothing: `compose.yaml` passes
`.env` with `env_file:`, so its values are baked into the container's environment when the container is
*created*, and the file is not mounted. A restart would not have helped either - that restarts the same
container with the same environment. Only a recreate would, and recreating the bridge to add one id ends
every conversation it is carrying.

So the list goes where the two processes can actually meet: `./data:/data` is a volume, already shared, and
already how `state.json` passes between them. `allowed_users()` reads `data/allowed-users.json` on the gate
check, at the cost of one `stat` per privileged action.

**Precedence is stated rather than implied.** The file wins whenever it exists - *including when it lists
nobody*, which is the operator turning the gate off - and `TG_ALLOWED_USERS` is what a rig starts with before
anyone has opened the panel, so `bootstrap.sh` can still seed one and nothing there has to change. A file
that cannot be parsed changes nothing and the last good answer stands: a half-written file is a moment, not
an instruction, and the wrong moment to drop a gate is while it is being set.

The page says `Діє з наступного повідомлення, перезапуск не потрібен` because that is true. Had it not been
true, it would have had to say the opposite instead; a setting that renders but does not take effect is worse
than no setting.

**The list is still empty.** It was set to two fake ids, verified end to end, cleared, and the file deleted.
Populating it decides who can operate the bot and remains the owner's call, exactly as `rig-bridge-33` left
it. The acceptance clause that task still owes - two presses from two different Telegram accounts in one
allowed group - is unchanged by this and is still owed; what this removes is the need for an ssh session in
order to get there.

## The default language

`rig-i18n-28` closed the dangerous half - nothing in `bridge.py` names a language to a model any more - and
listed what was still owed. One item was that `DEFAULT_LANG` is written by `bootstrap.sh`, described in three
documents and **read by nothing**, which that task rightly calls worse than having no setting: the
troubleshooting guide tells the owner to change a value that cannot change anything.

It now has a reader, and the choice of *which* reader is the substance. It is the brief of a room dispatched
from the panel, and only that. That is the one case the rest of the rig cannot cover: nobody has written into
such a room, so "answer in the language you were written to in" has no input to mirror, and what the room
writes into a task file is whatever the model happened to pick. Everywhere a person is actually writing,
their language still wins and this is never consulted.

This is deliberately the opposite shape to the literal `rig-i18n-28` removed. That one was a language *name*
hardcoded in the source, injected mid-conversation, overriding the neutral rule. This is a value the operator
set, read from a file, used only where there is nothing to mirror, saying in the same breath that a person's
own language outranks it - and, with the value empty, adding nothing to the brief at all. Empty remains the
right default for a fresh rig.

The panel's existing `lang` setting is untouched: it is the language of *the panel's own interface* in this
browser, which is a different question, and conflating them would create the second answer to "what language
is this rig" that `rig-i18n-28` warned about. They sit in different sections and each hint says which is
which.

## What the page grew

A third section, `Риґ` / `Rig`, for `/etc/rig.conf` - the file that holds what differs between one rig and
the next. It is its own section because it is the only thing on that page about neither the panel nor the
messenger, and because the audit below found more that belongs there. `where: "rig"` joins `browser`, `host`
and `bridge` as a write path, with `rig_conf_write()` built to the same rule `env_set` already followed: every
key that was in the file has to still be in it afterwards, or nothing is written.

Adding a setting is still one schema entry and nothing else. The page has no markup per field.

## The audit: what else needs an ssh session today

Grounded in what exists, ranked, and **not built** - the owner asked what is missing, not for a
config-management project. Each names the file and line it lives in today and what reads it.

| # | Setting | Lives today | Read by | Why it belongs in the panel |
|---|---|---|---|---|
| 1 | `MAX_ACTIVE_TASKS` | `bridge.py:1351`, the literal `"2"` | `bridge.py:1384`, and the refusal at `1612` | the throughput/spend dial for the whole rig. Bound it 1-4: the comment above it records that at 3-4 agents a canvas API step goes from 0.04 s to 60 s |
| 2 | `TOOL_EVENTS`, `RICH_TABLES`, `STREAM_DELTAS`, `ASK_BUTTONS`, `AUTO_CLOSE_TOPIC` | `compose.yaml:34-43` | `bridge.py:2137`, `2160`, `3425`, `550`, `5708` | five pure "how noisy is my Telegram" preferences, one group, highest value for the work |
| 3 | `DISPLAY_TZ` | `bridge.py:2296`, literal `"Europe/Kyiv"` | `local_hm()` at `bridge.py:2313` | the container runs UTC and the human does not. Expose the zone only and derive the offset - `DISPLAY_OFFSET_HOURS` beside it can disagree with it |
| 4 | `BUDGET_WARN_AT` | `bridge.py:6202`, `"0.8"` | `bridge.py:6251` | "warn me at 80%" is a tolerance. Clamp it: `0` silences the warning and looks identical to nothing being wrong |
| 5 | `GOAL_ITERATIONS`, `GOAL_REDRIVES`, `GOAL_COOLDOWN` | `bridge.py:6696`, `6718`, `6722` | `set_goal()` at `6707`; the ceiling enforced at `9911-9916` | how far an unattended agent runs before a human is asked. The most expensive knob on this list - bound it and show it beside the budget warning |
| 6 | `AGENT_MEM`, `AGENT_MEM_SWAP` | `/usr/local/bin/container-limits:13-14` | `container-limits:20`, timer active | the other half of #1 on a single box. **Not in the repo at all** - the host copy is the only copy, which is its own finding |
| 7 | `RETIRE_*` | `conv-retire.service:7-10` **and again** as `-e` flags on its `ExecStart` | `data/tools/conv-retire.py:27-29`, `:74` | conversation retention, with a dry-run switch. Fix the duplication first: the `-e` flags win, so editing the `Environment=` lines changes nothing. Its timer is currently `disabled` |
| 8 | `/etc/site-watch.conf` `skip=`/`extra=` | the file **does not exist** on 109; only `site-watch.conf.example:8-12` documents it | `site-watch:39`, parsed at `:102-125`, timer active | "stop paging me about this one, it is down on purpose". Render `skip` as checkboxes over what ServerKit returns, not free text |

Every one of #1-#5 and #7 shares the obstacle solved here: read once at import, from an environment that is
fixed when the container is created. Any of them going into the panel needs either this task's shape (a file
under `data/`, read live) or an honest "this needs the bridge to be recreated" in the UI and a button that
does it. That decision should be made once, for all of them, rather than per setting.

### Deliberately excluded, as secrets

Never to be displayed, and none of them was read, printed or handled beyond confirming a key name exists:
`TG_BOT_TOKEN` (already in the panel write-only, and `settings_read` drops it), `LITELLM_KEY`,
`CANVAS_SESSION_KEY` and `WEBHOOK_TOKEN` in the bridge's `.env`; `LOCAL_BACKEND_API_KEY`, `OH_SECRET_KEY` and
`OPENROUTER_API_KEY` in the canvas's; `SERVERKIT_EMAIL`/`SERVERKIT_PASSWORD` in ServerKit's. Also excluded:
`RIG_CHECK_KEY`, `PANEL_TOKEN_FILE` and `REVIEW_TLS_KEY`, which are *paths* to private key material - a path
is a pointer to the key and belongs on the page no more than the key does.

### Deliberately excluded, as not preferences

`LITELLM_URL`, `SK_MCP_URL`, `CANVAS_BASE_URL`, `OH_BASE_URL`, `APPHOST`, `WEBHOOK_PORT`, `PROJECTS_ROOT`,
`WORKSPACE_ROOT`, `STATE_PATH` - addresses and paths of one machine, where a wrong value is a broken rig and
not a taste; `/etc/rig.conf` already owns the ones that differ between rigs. `CANVAS_LANES` likewise: it must
mirror the gateway's `LANES` by construction. And roughly twenty internal tuning constants in `bridge.py`
(`TOMBSTONE_TTL`, `ECHO_WINDOW`, the `*_EDIT_SECONDS` group, `ORPHAN_*`, `TG_PER_MIN` and others) which have
real readers but which nobody tunes on purpose.

## What is still owed

* **The list itself.** Empty, by design, and the owner's to fill.
* **`rig-i18n-28`'s remaining items are untouched here.** `bootstrap.sh:238` still writes `DEFAULT_LANG=uk`
  rather than `${DEFAULT_LANG:-}`; `system-suffix.md` still ships the rendered literal `**uk**` and
  `oh-provision:92` installs it byte-for-byte; `SETUP-NEW-RIG.md:486-488` still describes the old procedure;
  and `publish-audit.py` still has no rule for a hardcoded natural language. That task stays open. What
  changes is that `DEFAULT_LANG` is no longer a value with no reader, so fixing the rest now has a point.
* **The other no-conversation readers.** `rig-overseer`'s nightly digests, systemd notifications and task
  files are the same class as a dispatched brief and could read `DEFAULT_LANG` the same way. One proven reader
  was enough to stop it being a dead setting; the rest is a separate change.
* **The eight candidates above**, and the one decision they share.
* **`container-limits` is not in the repo.** `grep -rn AGENT_MEM` over the tree returns nothing while
  `/usr/local/bin/container-limits` runs on a timer on 109. A host-only script is one outage away from being
  gone.
