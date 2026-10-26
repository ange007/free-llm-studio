# When something looks broken

Every entry here is a real failure from this rig, and every one of them **looked like something else**
first. That is the point of the file: the symptom you see and the cause are usually in different places.

## The bot does not answer at all

| Check | Command | What it means |
|---|---|---|
| the token is right | `/id` to the bot | no reply → `TG_BOT_TOKEN` wrong, or Privacy Mode still on in BotFather |
| you are allowed | `docker logs studio-bridge` | an empty `TG_ALLOWED_CHATS` lets **nobody** in — that is the default |
| the bridge is up | `docker ps --filter name=studio-bridge` | no restart policy on purpose: a dev stack does not resurrect itself |

## The agent answers in the wrong language

The rule lives in `/etc/openhands/system-suffix.md` and is distributed by `oh-suffix-patch.py`. If the
answer language is wrong:

1. `oh-apply-config` was never run after the edit, or
2. the suffix did not reach the backend — check that `settings.json` contains a line from it.

The rule mirrors the language of the request; the fallback when a request gives no signal is
`DEFAULT_LANG` in `/etc/rig.conf`. Leave it empty and the agent only mirrors.

Where it actually leaks, measured: not the answers but the `thought` on each action (18 of 300 in the
intended language) and the `finish` message. Both are forwarded to the chat verbatim.

## "This integration does not exist" — but the MCP server is running

MCP tools are frozen into a conversation when it is created. Restart the MCP container mid-conversation
and that conversation is **without tools forever** — the agent is telling the truth as it sees it. Only a
new conversation fixes it.

A related shape: every call returns `Unknown tool: 'serverkit_...'`. The server answers to both
`run_tests` and `serverkit_run_tests`; OpenHands strips the prefix using a list fetched at conversation
start, and a restart makes that list stale. The connection is fine — the naming is not.

## Everything got slow, or answers stopped coming

```bash
llm-verify        # every tier, one call each — should be zero FAIL
llm-stats 1       # last hour: calls, failures, average seconds per alias
```

Common causes, in the order they actually occur:

- **a daily quota is spent.** Google's free tier is ~20 requests/day *per model*, not 500. The chain
  moves to a fallback and you see a weaker model, not an error;
- **a cold third-party model on NIM.** NVIDIA's own models are warm; others can hang for 100 s. A short
  timeout (25–30 s) is the cure, not patience;
- **the subscription purse is spent.** `quota-watch` writes its windows to
  `/etc/litellm/quota-state.json`; once any of them reaches its stop share the gateway's `quota_gate` stops
  asking that provider until the window's reset.

## The gateway is up but refuses connections

Read the traceback before rolling anything back. Two shapes seen here, both from a reinstall rather than
a version:

```
ModuleNotFoundError: No module named 'prisma'
Unable to find Prisma binaries. Please run 'prisma generate' first.
```

`uv tool install --force` rebuilds the venv and drops anything installed alongside. The full command is
in `SETUP-NEW-RIG.md`, section 4a-2. Rolling back to the previous version does **not** help — it fails
identically, which is exactly how twelve minutes were lost here.

## The agent says a file is missing, or a site returns 500 after an edit

The agent's editor saves through a temporary file and `rename`, and `rename` does not apply the
directory's default ACL. The file lands as `0600`, php-fpm runs as another uid, and the site answers 500
with nothing about permissions in the message. `shared-perms-guard` restores world-read every 5 minutes;
run it by hand if you are in the middle of something.

The same cause with a different face: `SyntaxError: Unexpected token '<'` from something parsing JSON, or
`Trait "…" not found` while the file is right there at 644 — that one is a directory at `0700`.

## The agent redoes work it already finished

Context condensation rewrites the goal: the summary carries a "what the user wants" field that lags, and
once came out empty. `keep_first: 24` does not protect the current task — it pins the **first** one.

What helps: `/clear <next task>` announces the new goal explicitly, and the bridge keeps your last five
instructions outside the conversation and restores them after each condensation.

## A conversation is running but nothing happens

- `409 already running` means work is happening; `finished` is a state of a **turn**, not of the task.
- An error with `retryable: false` must never be retried — a watcher and a broken conversation will spin
  each other otherwise (measured: 57 crashes, zero actions).
- A stalled conversation is now caught by the canvas's own `stuck_detection` (set at creation on every
  room), which replaced this rig's home-grown silence counters — those used to watch the age of the last
  event against the clock and were measurably less precise about it.

## Tests pass locally and fail on the rig, or vice versa

The test run uses the **seeded development database**, not sqlite in memory (the sqlite lines in
`phpunit.xml` are commented out). So:

- create nothing the seeder already made — `Role::create` collides or creates a duplicate under another
  guard;
- wrap your own rows in `DatabaseTransactions`; `RefreshDatabase` drops the seeded data other tests rely on;
- for anything that must not see other rows, ask for an isolated tree: `sk-run --in=<key>`.

## A room fails with "No deployments available for selected model", even on a lane with a fallback chain

`lane_wait.py` answers this. A room request (key `room-*` or `oh-telegram-*`, not a stream) whose whole chain is
cooling or at its rpm is no longer answered 429 at once: it sleeps to the earliest return - a cooldown end from the
router, a spent provider's return from `quota_gate` - and walks the chain again, inside
`min(rig_chain deadline, start + 240 s) - 20 s`. Look in the journal (`journalctl -u litellm | grep "lane_wait:"`):
`waited: <lane>, <key> was answered after N s` means it worked; `gave up: ... out of quota until <ISO T>` is the one
clear 429 a caller gets when the return is past the bound (the caller sees the time; nothing is wrong with the
gateway). A 429 to a room key with NO `gave up` line before it is a bug: a stream, a non-room key, the master key
and a `chain_deadline` stop never wait, by design. `llm-stats --stall` prints the counts per hour. History:
`rpm_gate.py` (deleted) decided once, before the call, and never saw a chain that went bad during the walk
(`docs/research/2026-10-04-gateway-no-stall-design-review.md`).

## Nothing above matches

`rig-inventory` from the hypervisor gives all machines in one report: containers running and stopped, our
timers and whether any failed, and scripts that nothing references. `log.md` holds dated entries with the
causes — including the dead ends worth not retrying.
