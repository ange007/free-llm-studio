---
id: rig-canvas-2026-09-27-pilot-trim-observations-and-cache-reads
project: free-llm
source: owner-report
severity: moderate
depends_on: []
evidence:
  - "Hook point measured directly against the deployed SDK, not guessed from another version's docs:
    agent-canvas 1.21.0 pins `openhands-sdk`/`openhands-tools` 1.49.3 (`devtools-stacks/agent-canvas/
    ROLLBACK-20260922-1500.md`). At that exact tag (`gh api .../contents/...?ref=v1.49.3`),
    `openhands-tools/openhands/tools/terminal/constants.py:MAX_CMD_OUTPUT_SIZE=30000` and
    `openhands-tools/openhands/tools/file_editor/utils/config.py:MAX_RESPONSE_LEN_CHAR=16000,
    SNIPPET_CONTEXT_WINDOW=4` already do head+tail truncation on every terminal and file_editor
    observation - terminal's is persisted (`full_output_save_dir=conv_state.
    env_observation_persistence_dir`, outside the room's own tree); file_editor's is not persisted at
    all (dropped). Neither keeps failure lines specifically, and terminal's own cap (30,000 chars) is
    far bigger than a small-provider lane's budget - the whole premise of `docs/research/2026-09-27-
    small-models-in-rooms.md`. Confirmed against this SDK's own hook docs
    (`docs.openhands.dev/openhands/usage/customization/hooks`) that `PostToolUse` 'cannot block' and
    its output schema has no field that replaces `tool_response` - so a hook cannot shrink an
    observation the tool already produced; only `PreToolUse` (deny + reason, the shape
    `dedupe-reads.py`/`big-read-guard.py` already use, live since 2026-09-21) or something outside the
    hook system entirely (a pipe the command runs through) can act before the content exists."
  - "This closes two already-proposed tasks with a single mechanism: `docs/TASKS/proposed/rig-canvas-
    2026-09-27-one-tool-observation-can-blow-past-the-context-window.md` (a single observation, not the
    condenser, is what pushed one call in `0b043ca4` to 253,058 and 284,249 prompt tokens against a
    262,144-token window) and `docs/TASKS/proposed/rig-canvas-2026-09-27-half-a-rooms-steps-go-to-
    re-reading-files-it-already-read.md` (13.5-52% of all actions, 80-98% of `FileEditorAction` calls
    specifically, across six sampled rooms, are `view` re-reads of a file already read unchanged)."
  - "Deployed live on devtools LXC 109 and proven end to end in production (not a dry run): the idempotent
    patch `rig/.pilot-trim-and-cache-hooks.py` wrote `obs-cap.py` (new), `obs-cap-guard.py` (new), and
    edited `dedupe-reads.py`/`hooks-dispatch.py` under `/root/.openhands-canvas/hooks/` - re-read fresh
    per tool call, no container restart needed. md5 parity confirmed repo==live for all four files; a
    second run of the patch reported all four 'already installed' (idempotent). A real verbose command
    piped through `obs-cap.py` inside the live `agent-canvas` container (1,002 lines, one `FAIL:` line
    buried in the middle) came back capped with the `FAIL:` line intact and the untouched original saved
    to `.freellm/obs/1.txt` (11,806 chars) with a working `.gitignore` self-registration. A `terminal`
    call with a verbose test command was denied end-to-end through the real `hooks-dispatch.py`
    dispatch chain for a session_id carrying a `pilot-<cid>.json` marker (`{\"trim\": true}`), and
    allowed with no output at all for a session_id with no marker - proving the pilot's central safety
    property (`hooks-dispatch.py`'s own dispatched order: deny-shared-checkout-writes, deny-git-writes,
    deny-db-reset, dedupe-reads, big-read-guard, obs-cap-guard, skill-on-tool) rather than assuming it."
  - "20 local unit/integration assertions (`.scratch/test-pilot-hooks.py`, not committed - throwaway per
    the scratch-dir convention) passed against the staged files before deployment: cap()'s head+tail+
    failure-line behaviour, `.freellm/obs/<n>.txt` persistence and self-`.gitignore`, the guard's
    pilot-off/pilot-on/already-bounded/benign-command/non-terminal-tool paths, and dedupe-reads.py's
    1st/2nd-allowed-3rd-refused plus a `view_range` never being refused even on a 3rd+ read."
  - "Pilot 3's ordering half applied and verified on the hypervisor without disturbing anything running:
    `systemctl show pve-container@109.service -p Requires -p After` now lists
    `mnt-pve-mega\\x2ddomains.mount` (a scoped drop-in, `pve-container@109.service.d/10-wait-for-mega.conf`
    - the generic template every other guest uses is untouched), `pve-container@109.service` stayed
    `active` throughout. Pilot 3's content-guard half (a `healthcheck:` on `/workspace/.keepme` in
    `devtools-stacks/agent-canvas/compose.yaml`) was applied by recreating `agent-canvas` after
    confirming 0 rooms `running` (`/api/dash/rooms`, checked immediately before) - container came back
    `health=healthy`, both prior cipher-shim patch log lines present, all 17 rooms still listed
    afterward, and a smoke-tested hook call still worked post-recreate."
acceptance: "Two full rooms dispatched with the pilot flag on (`pilot-room-flag.py <cid> on`) show, via
  `pilot-obs-measure.py <cid>`, a lower `redundant_view_share` than the 13.5-52% baseline range and no
  single `prompt_tokens` entry near a model's own context window the way `0b043ca4` showed (253,058/
  284,249 against 262,144) - or, if the session ends before two such rooms complete, this file records
  0 measured and the plan to collect them, which is what happened here (see Outcome)."
generated_by: measurement
proposed_on: 2026-09-27
---

# Pilot: trim tool/test observations and cache unchanged reads, gated per room

## What exists already, and what this adds

`dedupe-reads.py` (refuses a 3rd+ identical `view` of an unchanged file) and `big-read-guard.py`
(refuses a whole-file `view` over 500 lines) have been live since 2026-09-21 and already do most of
what pilot 2 asks for, in the only shape a `PreToolUse` hook can act in: deny, with a reason, before
the read happens. This pass:

1. **Gates both existing guards' wording behind an explicit, per-conversation opt-in** (a marker file,
   `pilot-room-flag.py`), so a room can be A/B'd without touching every room at once, and so nothing
   already running changes behaviour the instant these files are edited.
2. **Adds the short message form the brief asked for** - "unchanged since step N (`<lines>` lines);
   re-read with force if you need it" - for pilot-enabled rooms only. "Force" is not a new tool
   argument (changing a tool's schema needs a new tool name or no new conversation can be created,
   per `canvas-client-tool-versioning`); it is the `view_range` argument the tool already has, which
   `dedupe-reads.py` already lets straight through unconditionally.
3. **Adds the piece neither existing guard could do: shrinking a real, already-produced observation.**
   Confirmed against the SDK's own docs that no hook can do this (`PostToolUse` cannot block or replace
   `tool_response`); `obs-cap.py` is a plain pipe filter a verbose command runs through
   (`... 2>&1 | python3 /home/openhands/.openhands/hooks/obs-cap.py test`), so the shrinking happens
   before the terminal tool's own capture ever sees the full output. It keeps head, tail and every
   `FAIL`/`Error`/`Traceback`/`assert`/`✕` line, defaults to ~4,000 chars (`RIG_OBS_CAP_CHARS`), and
   saves the untouched original to `.freellm/obs/<n>.txt` in the room's own worktree (self-`.gitignore`d,
   so the bridge's own commit never picks it up). `obs-cap-guard.py` is what makes a pilot room actually
   use the pipe: it denies a recognised verbose command (test/build/install-ish, narrow list) that isn't
   already piped through something bounding its own output, with the exact pipe to add in the reason -
   the same "make it structural, not a request" answer `big-read-guard.py` already gave for `view`,
   applied to `terminal` this time, because research measured an in-prompt `| tail -40` instruction
   ignored in 3 of 3 rooms that hit the failure it was meant to prevent.

## What is out of scope here

- The SDK's own native truncation (terminal 30,000 chars, file_editor 16,000 chars) is not patched.
  Both are process-wide module constants baked into a PyInstaller one-file binary; the rig already has
  a proven mechanism for reaching into that binary (`rig-tools/canvas_ui_tool.py`'s cipher shims, `
  OH_EXTRA_PYTHON_PATH` / `--import-modules`), but every prior use of it was verified in a throwaway
  container before touching the live one (`ROLLBACK-20260922-1500.md`), and this pass had no spare
  container to verify a constant-patch in that same way. If a future measurement still shows the
  native file_editor cap losing content with nowhere it's saved, that is the next place to look -
  starting from the same shim mechanism, with the same throwaway-container discipline.
- The 22,376-char `file_editor insert` echo named in `measurements/subagent-lane-pilot-2026-09-24.md`
  was not reproduced against the current, pinned SDK version. Reading the exact source at `v1.49.3`,
  every `file_editor` code path (`view`, `str_replace`, `insert`) funnels through one `_make_output`
  that already caps at 16,000 chars before that pilot ran (the same tag was live at the time) - so
  either that figure came from something other than the LLM-facing text (the raw event log also
  carries full `old_content`/`new_content` fields for the UI's diff view, which are not what reaches
  the model), or a now-unknown difference in how that pilot's sub-agent was wired. Left as an open
  question rather than resolved by assumption - it does not change what this pass could safely build.

## Measurement plan (not completed this session)

`rig/pilot-obs-measure.py`, proven against a real live room (`ea78bf37-84b4-4d5d-942d-7d2f40e81b80`,
374 steps, prompt-token p50/max 61,828/299,313, 30 non-ranged views with a 13.3% redundant share,
0 pilot-hook denials because the pilot flag was never on for that room), computes exactly the
acceptance metric from a room's own conversation events and `base_state.json`. To collect the 2 rooms
the brief asks for:

```
pilot-room-flag.py <cid> on            # as soon as rig-autodispatch creates a room, or by hand
# ... let the room run to completion (up to 300 iterations - hours) ...
docker exec agent-canvas python3 /path/to/pilot-obs-measure.py <cid>
```

This session ran `rig-autodispatch` in `on` mode with 0 rooms `running` at every check, and launched a
40-minute background watcher (`.scratch/pilot-watch-and-flag.py`, host-only, not committed) that flags
the next room autodispatch creates the instant it appears, so a real measurement has a chance to land
within the session; a room this size runs far longer than that window, so **0 of 2 rooms were
measured before this file was written**. Whoever picks this up next: check `/tmp/pilot-watch.log` on
109 first - if it flagged a room, that room already has the pilot on and just needs
`pilot-obs-measure.py` run against it once it finishes.

## Closed 2026-10-13 (triage): done

Evidence: trim default since 2026-10-06 (rooms.trim_terminal_output, settings.py ~137); obs-cap-guard.py header says pilot marker gates nothing; dedupe-reads live
