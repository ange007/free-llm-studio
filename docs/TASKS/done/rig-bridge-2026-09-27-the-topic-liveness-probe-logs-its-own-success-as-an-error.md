---
id: rig-bridge-2026-09-27-the-topic-liveness-probe-logs-its-own-success-as-an-error
project: free-llm
source: measurement
severity: minor
evidence:
  - "2026-09-27, bridge fe40807a: 99 of the 101 lines matching error|traceback in 30 min of
    `docker logs oh-telegram` read `telegram editForumTopic -> {'ok': False, 'error_code': 400,
    'description': 'Bad Request: TOPIC_NOT_MODIFIED'}`."
  - "topic_alive() (bridge.py ~4469) renames a topic to its own name on purpose, and TOPIC_NOT_MODIFIED
    is its 'alive' answer. The generic tg() wrapper logs every non-ok answer, so the probe's success
    fills the log. That is about 3 probes a minute. outbox_has_files() (~5268) records an earlier
    version of the same pattern, which ended in a 429 with a 30 s wait."
acceptance: "in 30 min of normal operation, zero TOPIC_NOT_MODIFIED lines in the bridge log, and
  topic_alive's call count per topic is bounded (cached for at least 10 min unless a send into that topic
  failed); a deleted topic is still detected - proven by deleting a test topic and seeing it revived."
generated_by: measurement
proposed_on: 2026-09-27
---

# The topic liveness probe logs its own success as an error

The log hides real errors behind 99 lines of an expected answer, and the probe costs API calls that a
cache would avoid. The fix has two parts: tg() passes a `quiet` set of expected descriptions, and
topic_alive() caches a positive answer per (chat, thread) for 10 minutes.

## Progress (2026-09-27)

Installed on bridge fe40807a via two idempotent patch scripts:
- `rig/.rig-bridge-2026-09-27-the-topic-liveness-probe-logs-its-own-success-as-an-error.py` -
  `tg(method, quiet=(), **params)` skips the failure log line when the description matches one of
  `quiet`'s substrings; `topic_alive()`'s self-rename call passes `quiet=("NOT_MODIFIED",)`.
- Same script adds `TOPIC_ALIVE_CACHE`/`TOPIC_ALIVE_TTL` (600 s): a positive answer is cached per
  `(chat_id, thread)`; `say_plain()`'s own DEAD_TOPIC detection on a real send pops the cache entry for
  that thread, so a topic that dies inside the window is not hidden behind a stale "alive".

Live md5: fe40807a -> ae626271, installed in place (bind mount), `docker restart oh-telegram`, clean
startup.

Measured after 35 minutes of normal operation (`docker logs --since 35m oh-telegram`):
- `TOPIC_NOT_MODIFIED`: 0 lines (was 99 in the 30-minute baseline above).
- `error|traceback`: 0 lines.
- The container did ordinary work in that window (goal-record polls, budget watch, event reads), not a
  quiet crash - `docker ps` shows it up the whole time.

**Not done live:** the acceptance's third clause ("a deleted topic is still detected - proven by
deleting a test topic and seeing it revived") needs deleting a real Telegram topic, which reaches
outside the LAN and needs the owner's own Telegram client - out of scope for this session without
asking first (rig-change skill, "Ask first: ... anything that sends outside the LAN"). What is true by
reading rather than by that live test: the patch never touches `DEAD_TOPIC`/`revive_topic()` - the
actual detection and recreation on a real send - only wraps the *periodic probe* in a cache, and that
cache is explicitly invalidated the moment a real send proves a topic dead
(`TOPIC_ALIVE_CACHE.pop(...)` in `say_plain()`), so a topic that dies is caught on the very next send
regardless of the probe's own cache window.

Left in `proposed/`, not `done/`, until the live-deletion clause is either proven or the owner accepts
the code-reading argument above in its place.

## Closed 2026-10-11

Fixed by 5d9d01e0 (archive: «feat: the review list groups by project/task, says why a card waits…»): bridge.py topic_alive() caches a positive answer for TOPIC_ALIVE_TTL and passes quiet=('NOT_MODIFIED',) to tg(); a deleted topic is still detected (TOPIC_ID_INVALID) and revived. Verified live: docker logs oh-telegram --since 3h on 109 holds 0 NOT_MODIFIED lines.
