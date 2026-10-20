# Why the workspace rules say what they say

The always-on workspace skill (`devtools-stacks/oh-skills/01-workspace.md.tmpl`) and the worker brief
(`WORKER_BRIEF` in `review-server`) are rules only, since
`rig-skills-2026-10-03-the-workspace-skill-and-brief-are-essays`. Weak models follow short imperative
rules and ignore stories, and every story was paid for on every request.

The stories are here instead, for people. Each one is keyed to the rule it explains. Rule numbers are
the skill's.

## Reading and searching

- **Rule 6 (`rg`, never `grep -r` from a root).** `kontrl` alone is 1.2 GB. `rg -n "TariffOrder" kontrl/app
  kontrl/config` answered in 0.013 s; `grep -r` over two projects ran 45 s and was interrupted. The old
  skill said `rg` was not installed. It is mounted (`agent-canvas/compose.yaml`), and the suffix and the
  brief already told rooms to use it.
- **Rule 3 (`PROJECT-MAP.md` first).** One task spent most of its 58 steps working out where things were,
  then worked it out again after a compaction.
- **Rule 8 (outline before view).** Three pie-js rooms ran 41-52k prompt tokens per call on a 3,058-line
  file (`rig-canvas-2026-09-29-a-room-reads-whole-large-files-into-a-small-models-context`).
- **Rule 10 (one call, several reads).** On one cleanup task, 69 of 92 terminal calls were single reads:
  about 3.1 million tokens that batched loops would have saved.
- **Rule 11 (no third read).** One conversation opened `Tariff.php` 29 times and its plan 27 times
  (`dedupe-reads.py`).

## Calling tools

- **Rules 12-14 (exact fields).** Tool misuse ended 20 of 71 failed rooms (`room-failures.jsonl`,
  2026-10-03), concentrated on `file_editor`, `terminal`, `think` and `task_tracker`.
- **Rule 15 (`serverkit_` prefix).** The SDK prefixes MCP tool names with the server key only when a room
  has more than one MCP server. Bridge rooms (serverkit, websearch, conversation) see
  `serverkit_run_tests`; panel rooms (serverkit only) see `run_tests`. Measured on rooms `e1b893a8` and
  `c6f187d3`, 2026-10-03. The old skill named only the prefixed form.
- **Rule 16 (`worktree`).** A run without it goes against the canonical directory and the shared
  database, so it measures something other than the branch.

## Working

- **Rule 26 (first change within 30 steps).** On 2026-09-21 a room on a four-change task spent all 300
  steps on `view` and `cat` and died with no edit. Another made 98 ranged reads, 84 greps and four writes,
  none to source.
- **Rules 28-29 (split before code).** Measured 2026-09-29: `pie-js-12` took 5 review rounds and 3 fix
  rounds; `pie-js-15` ended `partial` after 3 review rounds; `pie-js-17` left a type error with tests green.
  All three started everything at once. The hand-made split (`pie-js-12-s1`...`-s5`, commit `6dec8ea` on
  `future`) is the template.
- **Rule 30 (files under 600 lines).** Three pie-js rooms quit within minutes on a 3,058-line file.
- **Rule 32 (test database).** On 08-21 the dev database said `Duplicate column` about a new migration and
  `Undefined column` in the tests at the same time. It cost half an hour.
- **Rule 34 (quote the error).** A guessed cause presented as fact once cost a dozen steps chasing a
  restriction that did not exist.
- **Rule 37 (do not stop to ask).** A panel room has no chat behind it. One room read files for five
  minutes and then asked for a path it could have found with `find`; the question ended the conversation.

## Plans and git

- **Rule 39 (one mark scheme).** Words (`Deferred:`, `(person)`) depended on the language of the plan.
  On 08-22 a plan held `- [ ] User: push task/...`, which the agent could never close, and the watchdog
  held the task forever. The marks `[-]` and `[@]` carry the meaning themselves. The watchdog counts only
  `- [ ]` (`rigcore/records.py` `open_plan_items`), and still skips the old words as a fallback.
- **Rule 40 (evidence after every tick).** On 08-21 a review found seven of eight closed items proven by
  tests already in master. Another run ticked 23 boxes while holding `Tests: 1 failed`.
- **Rule 41 (the rig commits).** `deny-git-writes.py` and `git-guard.py` refuse every git write from a
  room; the bridge commits when the room ends. The old skill said both "commits are forbidden" and "the
  bridge makes the commits". The bridge's no-commit nudge ("commit what you have now") is fixed separately
  in `rig-bridge-2026-10-03-the-no-commit-guard-asks-for-a-forbidden-commit`.
- **Rule 42 (earlier rooms' changes).** An overnight conversation decided a dirty tree was "the user's
  WIP", touched nothing and closed 0 of 9 items, although it had found a real breakage.

## Finishing and language

- **Rule 47 (language).** Over one night 92% and 90% of the utterances reached the chat in the wrong
  language. In three conversations, 18 of 300 thoughts came out in the intended language.

## Moved out of the always-on skill

These now load only where they apply: by keyword in a person's conversation, and in a worker room only
when the task file's `skills:` or the `site` profile names them.

- The outbox and handing files to a person: `ws-output`. On 08-22 two of four files sent were the room's
  own delivery checks.
- Dev sites over http: `ws-sites`. Over https, traefik's `http://` asset links were blocked as mixed
  content: 11 errors, 2 of 491 `<script>` tags loaded.
- Demos (`compose.demo.yaml`, `init_demo`, `serve_for`): `ws-demo`.
- The Laravel scheduler location and the project table: the project's own `AGENTS.md` and
  `PROJECT-MAP.md`.
