---
id: rig-overseer-2026-09-11-fix-room-creation-crash-that-emits-ukrainian-placeholder-and
project: free-llm
source: rig-overseer
severity: major
evidence:
  - "Rooms: 7049a360 error 'Розмову відкрито заздалегідь — задачі поки н' refusals 0"
  - "Rooms: 6e168af2 error 'Розмову відкрито заздалегідь — задачі поки н' refusals 0"
acceptance: "Room creation either succeeds or fails with a structured error code; no room reaches error state with a raw localisation string and zero model interactions."
generated_by: rig-overseer
proposed_on: 2026-09-11
---

# Fix room creation crash that emits Ukrainian placeholder and zero refusals

Two rooms (7049a360, 6e168af2) entered error state immediately with the same Ukrainian string and 0 refusals across two different models, indicating a deterministic failure during room initialisation before any model call.

> A draft, not a task. `rig-overseer`'s daily advisory pass wrote this from the digest of
> 2026-09-11; no mechanism on this rig reads `docs/TASKS/proposed/`, so nothing will pick
> it up. If it is real, a person moves it into `docs/TASKS/` - and should check its
> numbers first, because an LLM wrote the reasoning above from a digest, not from the
> system itself.

## Closed 2026-09-15: the premise was already wrong, and the evidence is now gone too

This draft sat in `docs/TASKS/proposed/` for four days with no diagnosis ever verified against the
canvas itself. Two things closed it, neither of them a code fix:

**1. The premise was already disproven two days ago**, in
`docs/TASKS/done/overseer-opus-2026-09-13-two-error-rooms-two-different-causes-and-a-retryable-one-nobody-retried.md`
(`supersedes: rig-overseer-2026-09-11-fix-room-creation-crash-that-emits-ukrainian-placeholder-and` in
its own frontmatter, but nobody had closed *this* file to match). That investigation read the two named
rooms' own event records on the canvas, not a digest, and found all three of this draft's inferences
wrong:

| this draft claimed | what the events actually showed (2026-09-13) |
|---|---|
| a deterministic crash during room init, before any model call | `7049a360` ran **133 events over 79 minutes** before its last event, a `LLMServiceUnavailableError` (`classification: transient, retryable: true`); `6e168af2` failed after 6s on `LLMBadRequestError: Invalid model name passed in model=code` (`classification: config, retryable: false`) - two real, unrelated gateway errors, not one deterministic init bug |
| "emits Ukrainian placeholder" | the string is the room's own `task` tag - `review-server`'s `dash_rooms()` (`devtools-stacks/host-scripts/review-server:1983`, read-only checked this session) reads it straight from `tags.task`; both rooms also carried a real `topic_url`, i.e. a Telegram topic a person opened ahead of assigning a task, a supported flow. Confirmed again this session: the string does not appear anywhere in this repo's code (`grep -r` for the Ukrainian text across `devtools-stacks/` matches zero source files, only `log.md` prose and other task/rollback docs) - it is operator-typed Telegram content, not a hardcoded fallback or a translation-table default, and unrelated to the `bridge.py`-sends-Ukrainian-to-the-model class of bug fixed in `docs/TASKS/done/rig-i18n-73-the-bridge-speaks-to-the-model-in-ukrainian.md` |
| "zero refusals ... before any model call" | `refusals: 0` because both rooms have `"keyed": ""` / `"key_alias": ""` - no per-room gateway key to attribute calls to, so `calls`/`refusals` read 0 for a bookkeeping reason, not a behavioural one |

**2. Verified live today (2026-09-15, ~19:37 UTC) that even the artefact is gone.** Neither `7049a360`
nor `6e168af2` exists on the canvas in any form any more:

- `GET http://127.0.0.1:8099/api/dash/rooms` on 192.168.1.232 (review-server, local, no auth needed)
  returns exactly 4 rows, all `"status": "running"`, none `error`, no `cid` matching either prefix.
- `GET http://127.0.0.1:8000/api/conversations/search?limit=100` on the canvas directly (same host)
  returns the same 4 items (`next_page_id: null` - not a pagination artefact) - the four live rooms this
  task was told not to disturb, created 2026-09-14/15.
- `docker exec agent-canvas ls /home/openhands/.openhands/agent-canvas/conversations/` lists 41
  persistence directories; none begins with `7049a360` or `6e168af2` (full-UUID prefix check). Querying
  either id directly against the canvas API returns a validation/404 error, not a record.
- `grep -c` for both ids against `/var/lib/review-server/room-audit.json` (the room-outcome-audit's own
  state file, which tracks every room it has ever retried, told, or answered) is 0 for both - the rooms
  were never touched by that tooling either; something else removed them from disk entirely, sometime
  between 2026-09-13 (when the superseding task confirmed they were still present, still `error`) and
  now. The container's own logs don't go back far enough to say when (it has restarted since; earliest
  retained line is 2026-09-15T11:24:03Z) - not investigated further, since the rooms being gone doesn't
  change the diagnosis, only removes the last artefact of it.

**No reproduction attempt was made against the provider gateway.** Reproducing would mean manually
opening a fresh Telegram topic without a task, which is normal operator action, not a code path with a
crash in it - the mechanism was already read and traced (operator-typed `task` tag, no code touches the
string), and spending a real model call to re-demonstrate a premise already disproven with primary
evidence would have cost provider budget for no new information. Today's live population is separate,
positive evidence the same way: of the 4 rooms actually running on the canvas right now, 0 are in
`error`, so nothing about today's dispatch path is producing this pattern either.

**Conclusion: not a defect, was not one four days ago either.** No code changed as part of closing this
- `bridge.py`, `review-server`, `model-plan`, and `config.yaml` were read (to trace `tags.task` and
confirm the Ukrainian string's origin) but not edited, consistent with this session's boundaries. The
acceptance criterion above ("room creation either succeeds or fails with a structured error code; no room
reaches error state with a raw localisation string and zero model interactions") was answered by
2026-09-13's finding that rooms already do fail with structured, classified error codes
(`LLMServiceUnavailableError` / `LLMBadRequestError`, each with a `classification` block) - the
"raw localisation string" was this draft's own misreading of a supported tag, not the room's actual
failure mode.
