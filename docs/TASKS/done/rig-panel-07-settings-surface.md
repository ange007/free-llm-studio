---
id: rig-panel-07-settings-surface
project: free-llm
source: decision
severity: major
evidence:
  - "adding a provider today: a key into /etc/litellm/.env on LXC 104, a basket in the catalogue, three limits in providers.yaml, sometimes PREFIX/KEY_ENV/API_BASE in model-plan - four files, one host, ssh only"
  - "the messenger is configured in three places at once: TG_BOT_TOKEN in /opt/stacks/oh-telegram/.env, the chat learned into data/state.json bindings, and TG_ALLOWED_CHATS which is empty here - a notifier had to read all three tonight to find where to send"
  - "the panel already writes state it owns: /var/lib/review-server/{demos.json,lane-pause.json,actions.log} - so a settings store on that host is not a new mechanism"
  - "the panel's language switch already persists in localStorage under `reviewLang`, and it is the only appearance setting that exists"
acceptance: "a Settings page where each section is rendered from a schema, not from hand-written markup: a provider key, a messenger, and the appearance can each be set from the browser, the values land where the tools already read them, no secret ever appears in the mirror in clear text, and every write is in actions.log with what changed and when"
generated_by: decision
---

# One place to configure the rig, and one mechanism behind it

Three questions came together: how do extra functions get configured from the dashboard, how does the
messenger get set there, and can it carry appearance settings. They have one answer, because the hard part is
the same in all three: **where a value lives decides how it is written, and a secret must never take the
scenic route.**

## Three destinations, three write paths

| what | where the value must land | how the panel writes it |
|---|---|---|
| provider keys, provider limits, quality floors | gateway host (`/etc/litellm/.env`, `providers.yaml`) | **request file in the mirror, encrypted; the gateway pulls** |
| messenger (token, chat, which events to send), room defaults, demo ports | devtools host, next to the panel (`/opt/stacks/oh-telegram/.env`, `/var/lib/review-server/settings.json`) | **written directly** - the panel already owns files here |
| appearance: theme, density, language default, which blocks are shown, refresh interval | the browser, plus a server-side default | **localStorage**, and one file for the default a new browser inherits |

The first row is the one with a rule attached. The mirror is synced by MEGA: a key written there in clear text
is a key in somebody's cloud. So the panel encrypts the secret to a public key whose private half never
leaves the gateway, writes the request, and `provider-apply` on the gateway pulls it, validates it, applies
it and writes back a result. No inbound port on the gateway, no ssh from the panel, and the worst a forged
request can do is fail validation.

The second row needs no such ceremony: the bridge's `.env` is on the same host as the panel, and the panel
already writes `demos.json`, `lane-pause.json` and `actions.log` there. Same host, same ownership, direct
write - with the token stored `0600` and never returned to the browser (the form shows `present / absent`,
never the value).

## The messenger, specifically

Today it takes three files to know where a message goes, and tonight's notifier had to read all three: the
token in `/opt/stacks/oh-telegram/.env`, `TG_ALLOWED_CHATS` (empty on this rig), and the chat the bridge
learned into `data/state.json` under `bindings`. That is why the first two notices went nowhere.

The settings page makes that one section with four fields and a test button:

* **platform**: telegram | ntfy | discord | none. `none` is a real option - the core does not notify, and
  `model-watch-notify` already reads its destination rather than assuming one.
* **token** (write-only, `present/absent` in the UI), **chat/topic** (a list, populated from the bridge's
  learned bindings so it can be picked rather than typed), and **what to send**: model checks, lane holds,
  room outcomes, review cards - each a checkbox, because every rig disagrees about which of these is noise.
* **test**: sends one message and shows what came back. A messenger that is configured but silent is the
  failure mode worth catching at configuration time, not at 3 a.m.

## Appearance

No secrets, so it is the simplest section and the one that proves the schema idea: theme (dark / light /
follow the system - the page is dark-only today), density (comfortable / compact), the default language, which
blocks are shown and in what order, and how often the page refreshes. Stored per browser under the key the
language switch already uses, with a server-side default in `settings.json` so a new browser starts where the
operator left it rather than at the factory setting.

## The mechanism, so that adding a setting is not a UI task

Each section is a **schema**, not markup: `{key, label_uk, label_en, kind, where, default, validate, secret}`
with `kind` in `text | secret | number | choice | switch | list`. The page renders the form from the schema,
the write path is chosen by `where` (`gateway` | `host` | `browser`), and validation runs twice - in the
browser for the message, and on the applying side because a stale page must not be trusted. Adding a setting
becomes one schema entry plus, where relevant, one line in the applier that knows how to write it.

`docs/providers-registry.json` (from `rig-model-04`) is the same idea for providers: name, env variable,
LiteLLM prefix, api base, whether free, where its limits are published. The Providers section is that
registry rendered through the same schema machinery.

## Work

1. `settings-schema.json` in the panel with the three sections above; the page renders it.
2. Direct-write path for `where: host`, with `actions.log` entries and `0600` on anything secret.
3. Appearance section end to end - the cheapest section, and it proves the rendering and the persistence.
4. Messenger section, including the test button and the chat list read from the bridge's bindings; then
   `model-watch-notify` and `canvas-lane-follow` read their destination and their event filter from
   `settings.json` instead of guessing across three files.
5. The gateway path (`provider-apply` + encrypted requests) - that is `rig-panel-06`, which this task shares
   the schema with.

## Acceptance

* the appearance section changes the page and survives a reload and a different browser;
* the messenger section sets a token nobody can read back, a chat picked from a list, and the test button
  reports what Telegram answered;
* `model-watch-notify` sends to what the settings say, and sends nothing when the platform is `none`;
* a setting added to the schema appears in the page with no other code change - proven by adding one;
* every write appears in `actions.log`; no secret appears in the mirror, proven by grepping it.

## Boundary

The panel configures; it does not become the source of truth. `providers.yaml` and the `.env` files stay
where the tools read them, and every value written from the browser is a value a person could have written by
hand - which is what makes this safe to hand over and safe to abandon.

## Execution log 2026-09-10 — rows two and three closed, one mechanism behind all of them

The first row (provider keys, encrypted in the browser to a pinned public key, applied by `provider-apply`
on the gateway) was already done and is `rig-panel-06`. This session closed the other two, and replaced the
markup they were rendered from.

### What was actually there when this started, read before anything was written

```
$ ssh root@192.168.1.152 "pct exec 109 -- curl -s http://127.0.0.1:8099/api/dash/messenger"
token_present: true, token_len: 46          (in /opt/stacks/oh-telegram/.env, 0600)
allowed: []                                 (TG_ALLOWED_CHATS empty, so nothing is pinned)
chats:   [{"id": "-1004363991898", "topics": ["🐛 Fix tariff benefits not editable in kontrl"],
           "projects": ["vicus"]}]          (learned by the bridge into data/state.json)
goes_to: "-1004363991898"                   (resolved: no pin, so the first learned binding)
platform: telegram,  events: {models: true, holds: true, rooms: true}
```

Exactly the three-places-at-once the evidence describes. The pairing that works is the fallback: nothing
pinned, and `model-watch-notify` picks the first learned binding.

### The measured gaps, and what closed each

**1. The messenger section was not rendered from a schema.** `SETTINGS_SCHEMA` held four appearance
entries and nothing else. The messenger's three fields and three switches were a hand-written
`FIELDS = [...]` array inside `PAGE_SETTINGS`'s own script, with its own renderer, its own value lookup and
its own save — which is exactly what the acceptance line rules out.

`.settings-one-schema.py`: the messenger moves into `SETTINGS_SCHEMA` (`platform`/`host`, `token`/`bridge`
`secret: True`, `chat`/`bridge` with `choices_from: "bridge_chats"`, and the three `notify_*` switches on
`host`). `settings_read()` now drops any entry marked `secret`, so a token cannot leave through it;
`settings_write()` refuses every `where` it does not own — `gateway` because it travels as an encrypted
request, `bridge` because `messenger_apply` is the only door into the bridge's `.env`, and a secret must
not have two. `settings_answer()` is the single answer the page renders from: schema with the chat list
resolved from the bridge's learned bindings, values, `present` + a length for the secret, the per-field
reader line, and where a notice would go. The page lost both renderers and got one, with the write path
chosen by `where`.

**2. The server-side appearance default was written and never read.** `settings.json` held
`{"lang":"uk","refresh":60,"theme":"dark","density":"comfortable"}` and `panel.js` read:

```
const theme = localStorage.getItem(LOCAL_PREFIX + "theme") || "dark";
document.documentElement.dataset.density = localStorage.getItem(...) || "comfortable";
const raw = localStorage.getItem(LOCAL_PREFIX + "refresh");   // null -> 60
let lang = localStorage.getItem("reviewLang") || "uk";
```

Four literals and no reference to the file: a browser with an empty `localStorage` started at the factory
setting no matter what the operator had saved. `page_body()` now writes the host's appearance defaults into
every page as a `panel-defaults` meta (same mechanism as the token and the key pin — in the document, so
the first paint is already right and there is no flash of the wrong theme), and `panel.js` reads them
through one `setting(key)` helper: this browser's choice, then the host's default, then the literal.

**3. A `where: browser` save never reached the host at all.** Found while proving (2):
`saveSection()` wrote `browser` settings to `localStorage` and stopped, so of the five appearance settings
the operator could change the *default a new browser inherits* for two (`lang`, `filter`) and not for the
other three. `.browser-setting-is-also-the-default.py`: a `browser` setting now goes both ways — into this
browser, and into `settings.json` as the default. That is the task's own sentence ("with a server-side
default in `settings.json` so a new browser starts where the operator left it"), and it is why
`settings_write` never refused `browser` keys: it was written for this and nothing sent them.

**4. Every appearance field printed "nothing reads this yet".** True when that fallback was written, false
the moment `panel.js` started falling back to them. `.settings-schema-adds-one.py` fills in the real reader
per field. A page that denies its own wiring is worse than one that says nothing.

### A setting added to the schema, appearing with no other code change

The acceptance asks for this proven by adding one. `.settings-schema-adds-one.py` adds exactly one
`SETTINGS_SCHEMA` entry — `filter`, the chip the review page opens on — and touches nothing else:
`panel_defaults()` already returns every appearance-section key, `page_body()` already writes them into all
four pages, and the page's one renderer already knows `kind: choice`. After a restart, with no page-side
edit at all:

```
Стартовий фільтр рев'ю   [host]
  select: у роботі (selected) / живе / злито / гілки немає / усі
  hint:   яку кнопку відкриває сторінка рев'ю в новому браузері
  reads:  the review page, as the chip it opens on when this browser has not picked one
```

Wiring it to *act* is a separate patch on purpose (`.review-filter-from-settings.py`, one line in the
review page), so the two claims are not proved by the same edit.

### No secret anywhere it is served, and none in the mirror

```
$ ssh root@192.168.1.152 "pct exec 109 -- python3 /tmp/proofs.py"
  TG_BOT_TOKEN in /opt/stacks/oh-telegram/.env: present, 46 characters (value never printed)
  its secret half alone: 35 characters
  .env mode: 0o600

1. the messenger form shows `present`, and no value appears anywhere it is served
  PASS   /settings?plain=1: 13370 bytes, 0 hits for the token, 0 for its secret half
  PASS   /api/dash/settings: 5239 bytes, 0 hits for the token, 0 for its secret half
  PASS   /api/dash/messenger: 761 bytes, 0 hits for the token, 0 for its secret half
  PASS   secrets in the answer: {'token': {'present': True, 'len': 46}} - present and a length, no value
  PASS   token not in values: values carries chat, density, filter, lang, notify_holds,
         notify_models, notify_rooms, platform, refresh, theme

2. no secret in the mirror in clear text
  PASS   mirror: /mnt/mega/free-llm/devtools-stacks searched, 0 files hold the token: none
  PASS   host-scripts/review-server: clean
  PASS   host-scripts/model-watch-notify: clean
```

The form shows `present, 46 characters` beside a password box with no value, in the DOM as well as in the
served bytes. The whole secret was searched for, and its secret half on its own, in case a prefix ever
leaked without the rest.

### Every write in actions.log, with what changed and when

```
2026-09-09 21:27:34 settings refresh -> {'refresh': 90}
2026-09-09 21:27:34 settings refresh -> {'refresh': 60}
2026-09-09 21:27:34 refused write /api/dash/settings -> {'from': '127.0.0.1'}
2026-09-09 21:28:32 settings density,filter,lang,refresh,theme -> {'theme': 'light', 'density': 'compact',
                                                'lang': 'en', 'refresh': 120, 'filter': 'all'}
2026-09-09 21:29:30 messenger test -1004363991898 -> {'ok': True}
2026-09-09 21:29:50 messenger save settings -> {'ok': True, 'did': ['TG_ALLOWED_CHATS pinned to -1004363991898']}
2026-09-09 21:29:54 messenger test -1004363991898 -> {'ok': True}
2026-09-09 21:30:03 messenger save settings -> {'ok': True, 'did': ['TG_ALLOWED_CHATS cleared - the
                                                notifier falls back to the learned chat']}
2026-09-09 21:30:07 messenger test -1004363991898 -> {'ok': True}
2026-09-09 21:30:28 settings density,filter,lang,refresh,theme -> {'theme': 'dark', 'density': 'comfortable',
                                                'lang': 'uk', 'refresh': 60, 'filter': 'working'}
```

Refused writes are logged too. A `messenger save` line names the key and says how it changed; it never
carries a value for the token — the entry for a token replacement reads `TG_BOT_TOKEN replaced (46
characters)`.

### A test message actually delivered, and the pairing still works

Driven from the page's own button, three times, around a pin and an unpin:

```
test (as found, not pinned)   -> "delivered to -1004363991898 as message 10407"
save: pin the learned chat    -> "TG_ALLOWED_CHATS pinned to -1004363991898"
                                 notice: "a notice goes to -1004363991898  pinned"
test (pinned)                 -> "delivered to -1004363991898 as message 10408"
save: clear the pin (restore) -> "TG_ALLOWED_CHATS cleared - the notifier falls back to the learned chat"
                                 notice: "a notice goes to -1004363991898  not pinned"
test (restored)               -> "delivered to -1004363991898 as message 10409"
```

The token badge read `present, 46 characters` before and after every one of those saves: an empty box means
"leave what is there", so a redraw cannot clear a working token. The bridge's `.env` came through intact —
`env_set` refuses a write that would drop a key it found, and the count is the proof:

```
/opt/stacks/oh-telegram/.env.bak-panel : 13 keys
/opt/stacks/oh-telegram/.env           : 13 keys
keys the panel would have dropped: none      keys the panel added: none      mode: 0o600
```

The rig is left exactly as it was found: `TG_ALLOWED_CHATS` empty, `goes_to: -1004363991898` by fallback,
platform `telegram`, all three event switches on.

### A fresh browser inherits the host's default

Set from the page to five deliberately non-factory values, then `localStorage.clear()` and a reload of the
review page:

```
saved:            "theme, density, lang, refresh, filter → збережено · збережено в цьому браузері"
settings.json:    lang=en refresh=120 theme=light density=compact filter=all
localStorage:     []                                        (cleared, nothing stored)
meta panel-defaults: {"theme":"light","density":"compact","lang":"en","refresh":120,"filter":"all"}
what the page did with it:
  documentElement.dataset.theme    = light
  documentElement.dataset.density  = compact
  documentElement.lang             = en
  body background                  = rgb(247, 248, 250)      (light, not #0f1115)
  refreshSeconds()                 = 120
  chips                            = working 7 / live 0 / merged 0 / branch gone 0 / all 7 [selected]
  top bar                          = "review changes" (English)
```

Every one of those five was a hard-coded literal before this. Then set back to
`dark / comfortable / uk / 60 / working`, which is where the rig is now.

### POST without the token is 403 on both ports

```
8099 (machine) without: 403 {"ok": false, "error": "this write needs the panel's own token. Open the panel
                             and act from the page, or send the X-Panel-Token header with the contents of…"}
8099 (machine) with:    200 {"ok": true, "changed": {}, "refused": {}}
8099 (machine) wrong:   403
8100 (operator) without: 403       8100 (operator) with: 200       8100 (operator) wrong: 403
/var/lib/review-server/panel-token: mode 0o600, 43 characters
```

The check is unchanged; it was exercised on both listeners, with no token, with the right token and with a
token one character off.

### The providers section, and why it is not rendered from this schema

It cannot be, without either weakening the encryption path or inventing a second and much richer schema
dialect, so it was left alone. What it is: 49 provider **records** on their own page, each a card with a
key box, an api_base, four numeric limits, a paid switch and four action kinds (`apply`, `check`,
`set_base`, `remove`), where the key is encrypted in the browser with `crypto.subtle` RSA-OAEP to a key
checked against a pin in the panel's own code, and the request is abandoned rather than sent if that
cannot be done. The schema in this task describes *one setting per entry with one value*; a provider card
is a repeated record with a per-field client-side transform and four verbs. Expressing that would mean
adding row-repetition, an encrypt-before-send hook and action dispatch to the schema — i.e. rewriting
`encryptSecret`'s call sites to satisfy a form generator, which is the one part of this system where a
mistake ships a key to somebody's cloud. Verified still working on 8100 after these changes:
`isSecureContext: true`, pin present, `CAN_ENCRYPT: true`, 49 cards, 43 key boxes enabled, 0 console
errors.

The registry idea from `rig-model-04` is unaffected: the Providers page reading
`docs/providers-registry.json` is a different sharing, and it already does.

### Files, and the mirror

`review-server` 5798 → 5949 lines across five patches, each with its own `.bak-<slug>`:
`.settings-one-schema.py`, `.settings-schema-adds-one.py`, `.review-filter-from-settings.py`,
`.browser-setting-is-also-the-default.py` (and `.working-room-not-merged.py` from `rig-panel-11`).
`panel.js` 603 → 632 lines. Mirrored with `stacks-backup` and at parity in all three places:

```
6cadc7ba589063539e5740bf5f4ec7b7  /usr/local/bin/review-server
6cadc7ba589063539e5740bf5f4ec7b7  /mnt/mega/free-llm/devtools-stacks/host-scripts/review-server
6cadc7ba589063539e5740bf5f4ec7b7  /home/ange007/Domains/free-llm/devtools-stacks/host-scripts/review-server
4fe9e53b9af8a92740cdfc255aa343d0  /usr/local/share/review-panel/panel.js
4fe9e53b9af8a92740cdfc255aa343d0  /mnt/mega/free-llm/devtools-stacks/review-panel/panel.js
4fe9e53b9af8a92740cdfc255aa343d0  /home/ange007/Domains/free-llm/devtools-stacks/review-panel/panel.js
```

### What is left, and why this file stays open

Five of the six acceptance bullets are met. The one that is not:

* **"`model-watch-notify` sends to what the settings say, and sends nothing when the platform is `none`"** —
  not verified. The three readers (`model-watch-notify`, `canvas-lane-follow`, `room-outcome-audit`) were
  wired to read `platform` and the `notify_*` switches in an earlier session and the page now prints which
  script reads which field, but nothing in this session set `platform: none` and then proved that a real
  notice was suppressed. Doing it honestly means driving each of the three scripts with the platform off
  and with it on, and reading the absence — a measurement, not a glance, and it belongs to whoever next
  touches those scripts. Until then the claim is unproven, so the file stays in `docs/TASKS/`.

One piece of litter noticed and deliberately not touched: `settings.json` still carries
`"notify_reviews": true`, left from the fourth switch that was removed when it was found to gate nothing.
No reader looks at it and no writer sets it; deleting it is a silent config edit for no gain.

## Execution log 2026-09-10 — the last clause closed: the suppression measured, not assumed

Closed the one gap the previous session left open: `platform: none` was never actually set on the live rig
and proven to suppress a real notice, for any of the three readers. This session did exactly that, for all
three, in both directions.

### What was read first

`/var/lib/review-server/settings.json` before anything changed: `platform: "telegram"`, all four
`notify_*` switches `true` (`notify_reviews` still the known-dead one, left alone as before). Backed up:

```
$ pct exec 109 -- bash -c 'cd /var/lib/review-server && cp settings.json settings.json.bak-platform-proof && md5sum settings.json settings.json.bak-platform-proof'
c66ae4c970fc3d84e049ec97b26dcbe7  settings.json
c66ae4c970fc3d84e049ec97b26dcbe7  settings.json.bak-platform-proof
```

All three readers (`model-watch-notify`, `canvas-lane-follow`, `room-outcome-audit`) carry the identical
`notify_platform(event)` function, byte-for-byte the same in all three files: reads
`/var/lib/review-server/settings.json`, returns `""` (nowhere) when `notify_<event>` is explicitly `false`
or when `platform` is `none`, else returns the platform string. `send()` (`model-watch-notify`) and `tell()`
(the other two) call it first and return before touching the network when it answers `""`.

### Why a direct call to `send()`/`tell()`, not a full dispatch-pause-resume cycle

Driving each script's *business* trigger for real (a stale-lane rate limit for `canvas-lane-follow`, a
finished-with-nothing-written room for `room-outcome-audit`) would have meant either writing into
`guard.json` — shared with `model-guard`/`model-health` on the gateway, which a third agent was working on
tonight — or dispatching a brand-new room into some project's `docs/TASKS`, an unbounded-duration side
effect on a live system, for a clause that is specifically about the settings gate, not about when each
script decides to speak.

Instead: a throwaway measurement harness (`/tmp/notify-proof.py`, never part of the repo, deleted after),
carried the same way as a real patch (`scp` → `pct push 109` → run), that loads the *installed* script as a
module (each has a `__main__` guard, so importing runs no business logic), calls its real, unmodified
`notify_platform()` and `send()`/`tell()` with a realistic message, and spies on `urllib.request.urlopen` so
a delivery is provable from Telegram's own response (`message_id`), not merely from the script's print
statements. This exercises the exact function `main()` calls, reading the real live `settings.json`, making
a real network attempt or none — the part this clause is about.

### `platform: none` — zero network calls, all three

```
$ pct exec 109 -- python3 -c "d=json.load(open('/var/lib/review-server/settings.json')); d['platform']='none'; json.dump(d, open(...,'w'), indent=1)"
platform: "none"

$ pct exec 109 -- python3 /tmp/notify-proof.py /usr/local/bin/model-watch-notify send models "..."
notify_platform('models') = ''
  (model notices are switched off in the panel settings - printing only)
function returned: False
network calls made during the call: 0

$ pct exec 109 -- python3 /tmp/notify-proof.py /usr/local/bin/canvas-lane-follow tell holds "..."
notify_platform('holds') = ''
  (holds notices are switched off in the panel settings - printing only)
function returned: None
network calls made during the call: 0

$ pct exec 109 -- python3 /tmp/notify-proof.py /usr/local/bin/room-outcome-audit tell rooms "..."
notify_platform('rooms') = ''
  (rooms notices are switched off in the panel settings - printing only)
function returned: None
network calls made during the call: 0
```

Not "the script printed something reassuring" — the spy sits underneath `notify_platform()`'s result at the
transport boundary, and it counted zero calls to `urlopen` in all three. No Telegram request was even
attempted, let alone one that could have silently failed.

### `platform` restored to `telegram` — a real message, all three, proven by Telegram's own reply

```
$ pct exec 109 -- python3 -c "... d['platform']='telegram' ..."
platform: "telegram"

$ pct exec 109 -- python3 /tmp/notify-proof.py /usr/local/bin/model-watch-notify send models "..."
notify_platform('models') = 'telegram'
  sent
function returned: True
network calls made during the call: 1
  -> https://api.telegram.org/bot<redacted, 46 chars>/sendMessage
     response: {"ok":true,"result":{"message_id":10419,...,"chat":{"id":-1004363991898,...},
                "text":"rig-panel-07 settings-surface proof model-watch-notify..."}

$ pct exec 109 -- python3 /tmp/notify-proof.py /usr/local/bin/canvas-lane-follow tell holds "..."
notify_platform('holds') = 'telegram'
  told Telegram
network calls made during the call: 1
  -> .../sendMessage
     response: {"ok":true,"result":{"message_id":10420,...}}

$ pct exec 109 -- python3 /tmp/notify-proof.py /usr/local/bin/room-outcome-audit tell rooms "..."
notify_platform('rooms') = 'telegram'
  told Telegram
network calls made during the call: 1
  -> .../sendMessage
     response: {"ok":true,"result":{"message_id":10421,...}}
```

`message_id` is Telegram's own, returned only on a genuine accepted delivery — not something either the
script or the harness can fabricate. Three scripts, three distinct message ids, same chat
(`-1004363991898`), the one the bridge already had bound. The asymmetry is exact: 0 network calls under
`none`, 1 accepted delivery under `telegram`, for every one of the three readers.

(The bot token appeared in the harness's own stdout, mid-URL, during this run — a full-secret measurement
value, never written to disk beyond this session's shell, redacted above and nowhere quoted at length in
this file. It was already excluded from `settings_read()`'s served answer and confirmed absent from the
mirror in the previous session; this session touched no file that could have carried it there.)

### Cleanup and restore

```
$ pct exec 109 -- diff /var/lib/review-server/settings.json /var/lib/review-server/settings.json.bak-platform-proof && echo IDENTICAL
IDENTICAL
$ pct exec 109 -- md5sum /var/lib/review-server/settings.json /var/lib/review-server/settings.json.bak-platform-proof
c66ae4c970fc3d84e049ec97b26dcbe7  settings.json
c66ae4c970fc3d84e049ec97b26dcbe7  settings.json.bak-platform-proof
$ pct exec 109 -- rm -f /var/lib/review-server/settings.json.bak-platform-proof /tmp/notify-proof.py
```

`platform` is back to `telegram`, the same value it was found at; every `notify_*` switch untouched; the
backup and the harness both removed, nothing left behind. `actions.log` was checked and carries no new
lines from this session — expected, since a direct call to `send()`/`tell()` never goes through
`review-server`, which is the only writer of that file, and `review-server` was not touched. The mirror was
checked again for the bot token (`grep -rl` across `/mnt/mega/free-llm`) and still holds zero copies.

### Verdict on this task file

All six acceptance bullets (the frontmatter's one sentence plus the five under `## Acceptance`) are now
backed by a measurement taken this session or the previous one. The one this session closed — `platform:
none` silences all three readers, `platform: telegram` lets all three send, proven by network-call counts
and Telegram's own delivery receipts, not by reading the code and assuming — is the one this file was left
open for. Moving to `docs/TASKS/done/`.
