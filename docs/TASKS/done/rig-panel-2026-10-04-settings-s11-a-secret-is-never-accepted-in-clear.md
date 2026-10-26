---
id: rig-panel-2026-10-04-settings-s11-a-secret-is-never-accepted-in-clear
project: free-llm-studio
source: measurement
severity: moderate
status: done
depends_on: []
evidence:
  - "settings.html saves the bot token as plain JSON to POST /api/dash/messenger (rigcore/panel/settings.py
    messenger_apply). The server accepts it on the plain :8099 as well as :8100, so on the plain port the token
    crosses the LAN unencrypted. Provider keys, by contrast, are encrypted to the gateway's public key before
    they leave the browser."
priority: P1
estimate_h: 1
triage: "Fixed on branch fix/settings-secret-clear (2026-10-19), open only until it is installed and the two POSTs below are run live. messenger_apply takes a token only from the TLS listener (the handler's `secure` flag) and refuses before anything is written; settings.html shows the https address instead of the box; tests/tier2/test_settings_secret_clear.py. Audit widened to every secret door of the panel: see Outcome."
resolved_on: 2026-10-26
---

# A secret is never accepted over plain HTTP

## What to do

1. `messenger_apply` refuses a non-empty `token` on a request that did not arrive on the TLS listener.
   The refusal names the https address.
2. The page hides the token box when `location.protocol` is not https and shows "замінити токен можна
   лише через https".

## Acceptance

- A POST with a token to `http://…:8099/api/dash/messenger` returns 400 and leaves `.env` unchanged
  (compare its mtime).
- The same POST on `:8100` succeeds.
- Neither answer contains the token.

## Audit and fix (2026-10-19, branch fix/settings-secret-clear)

Doors that take a secret or a value that can be one: `POST /api/dash/messenger` (bot token, pinned chat, allowed users, test),
`POST /api/dash/provider` (provider keys, plain settings), `POST /api/dash/settings`, `/api/dash/rigconf`, `/api/dash/room-key`, and
the `X-Panel-Token` check. Provider keys were already safe by design (RSA-encrypted in the browser, plaintext `secret` refused, the
request file holds ciphertext only); the panel's `.env` writes already went through `envfile` at 0600 with a 0600 `.bak-panel`.

Gaps found and closed (no value is quoted here):
1. the token was accepted on the plain :8099 listener (the task itself); now refused with 400 before any write, naming the https
   address, in both languages (`panel.settings.token_needs_https` / `token_no_https` when no certificate is installed);
2. `settings.html` offered the token box on http; now it shows the https address instead of a box;
3. the messenger test logged Telegram's error text to actions.log before masking it, and Telegram's errors quote the request URL,
   which holds the token; the answer, the log and the exception text are all masked now;
4. the pinned chat id was echoed in the save answer, in the test answer and as the actions.log target; now length and md5 only;
5. a malformed Telegram user id was echoed back (a token pasted into the wrong box would have been); now "entry N";
6. `/api/dash/provider` echoed and logged whatever was typed in `provider` and in the secret/plain setting names; now only a
   name-shaped, non-key-shaped value is repeated;
7. no last guard: every JSON answer and every actions.log line now passes `scrub.mask_known` (the gateway key, the panel token and
   the bot token this host holds, any bot-token shape, any long `sk-` key).

Accepted as is: the settings page's own answer still carries the pinned chat id (it is the selected option of the chat picker, shown
on the operator's own settings page, never in a log or a notice); the provider request files keep their default mode because they hold
ciphertext only (narrowing them is not done here: the carrier's reader was not checked). The panel token itself is served inside every
page by design (a CSRF guard, not a credential against the LAN); that is a separate decision and is not changed here.

Live logs on CT 109 (read-only, counts only): actions.log, the notices files, the last 30 days of the review-server journal and the 30
request files hold 0 lines of key-shaped text and 0 occurrences of the bot token or the gateway key as exact values.

## Done (audit 2026-10-26)

rigcore/panel/settings.py:435-454 messenger_apply refuses a bot token that did not arrive on the TLS listener (400, names the https URL, writes nothing, says no secret back); tests/tier2/test_settings_secret_clear.py posts a token to the plain port (lines 98, 112, 120).
