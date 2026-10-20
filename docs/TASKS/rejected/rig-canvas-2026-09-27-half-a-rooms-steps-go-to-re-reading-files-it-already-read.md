---
id: rig-canvas-2026-09-27-half-a-rooms-steps-go-to-re-reading-files-it-already-read
project: free-llm
source: measurement
severity: major
depends_on: []
evidence:
  - "Measured 2026-09-27 against the canvas events API for the six largest rooms of the last 14 days
    (`/opt/stacks/oh-telegram/data/run-snapshots/{*.goal.json,cards/*.json}` for identity, then each
    room's own `/conversations/<cid>/events/search` paginated correctly through `next_page_id` - an
    `offset`-based first attempt silently returned page 1 thirty times over and had to be discarded).
    `view` (a `FileEditorAction` that only reads, no `str_replace`/`create`) as a share of *all* tool
    actions in the room: `0c6429f5` (pie-js-15) 278/535 = 52.0%; `af4b7d15` (pie-js-12) 179/396 = 45.2%;
    `ea78bf37` (pie-js-18) 88/264 = 33.3%; `0b043ca4` (pie-js-19) 180/613 = 29.4%; `16e641ba`
    (kontrl-tariff-34) 40/269 = 14.9%; `1e162f29` (@foundation-test-11) 62/460 = 13.5%."
  - "Within `FileEditorAction` calls specifically, `view` is 80-98% of them in every one of the six
    rooms (`0c6429f5`: 278/288 = 96.5%; `16e641ba`: 40/41 = 97.6%; `af4b7d15`: 179/191 = 93.7%;
    `1e162f29`: 62/76 = 81.6%; `ea78bf37`: 88/104 = 84.6%). Only `0b043ca4` does substantial real
    editing (231 file-editor calls, 53 `str_replace`)."
  - "The re-reads concentrate on a handful of files per room rather than spreading evenly: `0c6429f5`
    touched `packages/element/src/pie-editor/overlays.ts` 125 times in one room; `0b043ca4` touched
    `packages/element/src/pie-editor/styles.ts` 154 times; `ea78bf37` touched `pie-editor.ts` 38 times.
    None of these files changed size dramatically between touches (the room was not re-reading because
    the file kept changing under it - these are the same room's own edits being re-viewed after each
    small change, over and over, rather than the room tracking what it already has)."
  - "Terminal commands repeat identically too, compounding the same waste: `0c6429f5` ran
    `git status --porcelain` (with a trailing echo) 13 times and the same
    `npx vitest run packages/core...` invocation 9 times; `af4b7d15` ran the same `npm test -- --run
    packages/c...` 9 times and the same `npx vitest run packages/core...` 9 times."
  - "This is steps spent, not tokens saved by the condenser: `af4b7d15` has already made 385 calls
    against its own configured `max_iterations` of 300 (read from its live `base_state.json`), and
    every `view` or repeated `git status` is one iteration of that budget gone without moving the task
    forward."
acceptance: "for a fresh room dispatched after the fix, re-running the same six-room-style event
  classification (`view` share of `FileEditorAction` calls, and repeat count of identical
  `TerminalAction` commands) on that room's own event stream shows redundant re-reads of an
  already-open, unchanged file dropping by a measured amount (the specific mechanism - a hook that
  short-circuits a `view` on a path with an unchanged mtime/hash since the room's own last view of it,
  or a system-prompt instruction plus a scripted check that it is followed - is an implementation
  choice, not prescribed here); verified by the same event-pull script re-run against the new room's
  `cid` and reporting the new percentage next to the six measured here."
generated_by: measurement
proposed_on: 2026-09-27
---

# Half a room's steps go to re-reading files it already read

## What it is

Six of the largest rooms in the last 14 days spend 13.5% to 52% of every tool action, and 80-98% of
every file-editor action specifically, on `view` - reading a file the room has already read, often the
very same file dozens of times in one room (`overlays.ts` 125 times in `0c6429f5`, `styles.ts` 154
times in `0b043ca4`). Terminal commands repeat the same way: the identical `git status --porcelain`,
`npm test`, or `npx vitest run` invocation run 9-13 times verbatim in a single room. None of this is
free - it is iteration budget (`af4b7d15` has already exceeded its own configured 300-iteration ceiling
at 385 calls) and prompt tokens (each re-view re-enters the file's full contents), and it is exactly the
kind of load the condenser then has to summarize away every ~15-20 calls.

## What it should become

A room does not re-read a file it already has, unmodified, in its own recent context - and does not
re-run a command whose output it has not acted on since the last identical run. The mechanism is not
prescribed: it could be a hook that intercepts `view` and returns "unchanged since your last view at
step N" instead of the full content, a system-prompt rule plus a lightweight check that flags a room
repeating an action, or something else - whatever is cheapest to build against this canvas's actual
hook/tool-call surface.

## How to check it is done

Re-run the same classification used to measure this (paginate `/conversations/<cid>/events/search` via
`next_page_id`, count `ActionEvent` kinds, tag `FileEditorAction` calls with `command == "view"`, count
identical `command` strings under `TerminalAction`) against a room dispatched after the fix, and report
the new `view`-share and top-repeated-command counts next to the six measured here. A meaningful
reduction, not a specific target number, is the bar - the six numbers above are the baseline.

## Boundaries

This does not touch the condenser (already correctly configured, verified separately in
`docs/research/2026-09-27-why-rooms-do-not-finish.md` section 2) and does not touch the review/merge
loop (out of scope here). It is purely about the main agent's own tool-call pattern before anything
reaches a condenser or a reviewer.

## Closed 2026-10-13 (triage): merged into rig-canvas-2026-10-04-mask-old-observations-instead-of-summarising-them

Every requirement and acceptance item was carried to the target under `## Merged from rig-canvas-2026-09-27-half-a-rooms-steps-go-to-re-reading-files-it-already-read.md (2026-10-13)`.
