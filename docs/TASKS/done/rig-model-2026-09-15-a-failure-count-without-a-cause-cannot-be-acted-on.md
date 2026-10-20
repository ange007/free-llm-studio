---
id: rig-model-2026-09-15-a-failure-count-without-a-cause-cannot-be-acted-on
project: free-llm
source: failure-attribution pass, 2026-09-15
severity: major
evidence:
  - "`usage.json` carried a class name and a count and nothing else. `devtools-stacks/litellm/model-usage-json:95-105` (pre-change): `FAILURES_SQL` selected `alias`, `coalesce(metadata->'error_information'->>'error_class','unknown') AS reason`, `count(*)`, `sum(prompt_tokens)`, `GROUP BY 1,2`, `LIMIT 20`. `docs/contract.md:52` described it as \"counts by error class\". The message beside it in the same JSON column was never read."
  - "The gap was load-bearing, not cosmetic. Measured on 104 over the 24 h to 2026-09-15 19:13:58 UTC: 2294 calls, 462 failed, of which 259 sat under three class names that name nothing - `Exception` 151, `HTTPException` 61, `KeyNotFoundError` 47. Grouping the same rows by `error_message` attributed **all 259, with zero residue**: 146 `No api key passed in.`, 5 `Malformed API Key passed in…`, 61 `401: LiteLLM Virtual Key expected. Received=gAAA****…=`, 47 `Authentication Error, Invalid proxy server token passed…` - one client, one route, three broken credentials."
  - "Getting there by hand took a `journalctl -u litellm` pairing script, a 5-minute `tcpdump` on port 4000 and six SQL queries against `LiteLLM_SpendLogs`. Every fact used was already in the row the snapshot was reading."
  - "The old `LIMIT 20` would have hidden causes once the group gained a dimension: the new query returns **38 rows** for the same window, and `model-usage-json`'s own run line now reports `38 failure kinds` where it previously reported 10."
  - "Unredacted, the messages would have been both a leak and a lie. The rejection text quotes a masked key and the **full sha256 token hash** (`Received API Key = sk-...Vaxw, Key Hash (Token) = 8b84808c4c3e…`), and `litellm-usage-push` copies this file into the MEGA-synced mirror - see `[[keys-on-the-mega-mirror]]`. It is also non-aggregating: Fernet output is non-deterministic, so one client's 61 `HTTPException`s were **17 distinct messages**, one per stored ciphertext, and would have filled the file with the same fault seventeen times."
  - "Live, after the change: `/etc/litellm/usage.json` `failures.day[0..2]` reads `{'alias': '', 'reason': 'Exception', 'message': 'No api key passed in.', 'failures': 146, 'tok_in': 0}`, `{'reason': 'HTTPException', 'message': \"401: LiteLLM Virtual Key expected. Received=<ciphertext>, expected to start with 'sk-'.\", 'failures': 61}`, `{'reason': 'KeyNotFoundError', 'message': 'Authentication Error, Invalid proxy server token passed. Received API Key = <key>, Key Hash (Token) =<hash>. …', 'failures': 26}`. `grep -c gAAA /etc/litellm/usage.json` -> **0**; no `sk-` value and no hex run of 16+ characters survives in the file."
acceptance: "`/etc/litellm/usage.json`'s `failures.day` rows carry a `message` that names the cause, the file contains no key material, and `version` is unchanged so existing consumers keep reading it. Verified by one `model-usage-json` run on 104 with the resulting rows quoted."
generated_by: failure-attribution pass
proposed_on: 2026-09-15
completed_on: 2026-09-15
---

# A failure count without a cause cannot be acted on - `usage.json` now carries the message

`usage.json` said `Exception 146`. `Exception` is a class name; it tells a reader nothing about whether
to ban a route, wait for a window, fix a schema or go and find a broken client. The message underneath it
said `No api key passed in.`, which tells them all of it - and that message was sitting in the same JSON
column the snapshot was already reading.

The day this was measured, that difference was worth 259 of 462 failures:

    reason              message                                              n
    Exception           No api key passed in.                              146
    HTTPException       401: LiteLLM Virtual Key expected. Received=…       61
    KeyNotFoundError    Authentication Error, Invalid proxy server token…   47
    Exception           Malformed API Key passed in. … `Bearer ` prefix.     5
    ------------------------------------------------------------------- 259, residue 0

One container, one route, three broken credentials - filed as
`proposed/rig-canvas-2026-09-15-the-canvas-model-info-probe-fails-254-times-a-day-and-says-nothing.md`.
Reaching that conclusion took a journal-pairing script, a packet capture and six hand-written queries. It
should have taken reading the file.

## What shipped

`devtools-stacks/litellm/model-usage-json`, `FAILURES_SQL`: the message is selected beside the class and
grouped on, and `LIMIT` goes 20 -> 40 because the group gained a dimension and a limit that silently
drops causes is the defect being removed.

Three transformations, each one load-bearing rather than tidy:

* **Flattening** newline/tab/`|` to spaces. `rows_of()` splits this tool's own `-A -F'|'` psql output on
  `|` and drops any line whose field count is wrong - so a message containing either would not arrive
  damaged, it would arrive *not at all*. Gemini's 429 body is multi-line and JSON error bodies contain
  pipes; both are live cases in this very window.
* **Redaction** of `gAAA…` -> `<ciphertext>`, `sk-...XXXX` -> `<key>`, 16+ hex -> `<hash>`. This file is
  copied into the MEGA-synced mirror, and the rejection text quotes a masked key and the full sha256
  token hash.
* The redaction is also what makes the **grouping** honest. Fernet output is non-deterministic, so 61
  identical faults were 17 distinct message strings; collapsed, they are one row reading 61.

**No version bump, deliberately.** `docs/contract.md` §2 tells a consumer to check `version` and refuse
rather than guess, so moving to 3 would make every current reader refuse a file that is a strict superset
of what it already reads - including `review-server`'s `usage_forward()`, which this pass was not to
touch. The field is additive and the contract documents it at the same version.

## Deployed and proved

Installed by `rig/.a-class-name-is-not-a-cause.py` following `rig/.deploy-refuses-a-no-op.py`: `ast.parse`
first, then five separate content markers, then the live md5 checked against the committed pre-change
version, then `os.chmod` to preserve the mode and an atomic `os.replace`, with a `.bak-a-class-name-is-
not-a-cause` beside the file and a read-back assertion that what is on disk is what was staged.

    deployed /usr/local/bin/model-usage-json (17673 -> 20390 bytes),
    md5 2bb291641a8ed1bd57234103a2c0ba19 -> 6340840d7dc77ad59b67ab8dbf25c44e,
    backup /usr/local/bin/model-usage-json.bak-a-class-name-is-not-a-cause

`2bb2916…` is exactly `git show HEAD:devtools-stacks/litellm/model-usage-json`, confirmed before the
write, so what was replaced was the committed version and nothing else. Re-running is a no-op that says
so and exits 0:

    already installed: /usr/local/bin/model-usage-json is byte-identical to the staged file
    (md5 6340840d7dc77ad59b67ab8dbf25c44e), nothing to do

A live run then wrote the file: `wrote /etc/litellm/usage.json: 7 rows in the last hour, 60 in the last
day, 25 hours of history, **38 failure kinds**, 11 services` - 38 where it used to report 10, and where
the old `LIMIT 20` would have truncated. `version` still reads `2`. `grep -c gAAA /etc/litellm/usage.json`
-> `0`, no `sk-` value and no 16+ hex run survives.

The first three rows of `failures.day`, verbatim:

    {'alias': '', 'reason': 'Exception', 'message': 'No api key passed in.',
     'failures': 146, 'tok_in': 0}
    {'alias': '', 'reason': 'HTTPException',
     'message': "401: LiteLLM Virtual Key expected. Received=<ciphertext>, expected to start with 'sk-'.",
     'failures': 61, 'tok_in': 0}
    {'alias': '', 'reason': 'KeyNotFoundError',
     'message': 'Authentication Error, Invalid proxy server token passed. Received API Key = <key>,
                 Key Hash (Token) =<hash>. Unable to find token in cache or `LiteLLM_VerificationTokenTable`',
     'failures': 26, 'tok_in': 0}

Acceptance met: the cause is named, no key material is in the file, and the version is unchanged.

---

> Written and verified 2026-09-15 on LXC 104. Read-only investigation throughout; the one write is the
> deploy above. No provider request was spent.
