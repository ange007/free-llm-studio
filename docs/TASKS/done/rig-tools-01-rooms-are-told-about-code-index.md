---
id: rig-tools-01-rooms-are-told-about-code-index
project: free-llm
source: owner-request
severity: major
depends_on: []
evidence:
  - "**A room's whole budget goes on finding code, and every step costs a whole context.** Room
    `902c23b8` ran 609 events against a 300-iteration cap and changed no source file at all. Of its
    263 `terminal` calls: 98 `sed -n` (every one a read, zero in-place edits), 84 `grep`, 29 `ls`,
    23 `cat`. Its 4 writes were a PLAN file at step 63, `/tmp/x` twice, and the PLAN again at step 263.
    Measured the same day: 58,000 input tokens per call on the `plan` lane, 50,700 on `review`, so
    those ~234 search-and-read steps cost roughly 12M input tokens to answer \"where is the code that
    does X\". The rig's whole day was 65.9M input tokens over 1730 calls for zero completed tasks."
  - "**The tool that answers those questions in one call now exists and is installed.**
    `devtools-stacks/host-scripts/code-index`, md5-identical to
    `/opt/data/cloud/mega/Domains/.tools/code-index` = `/workspace/.tools/code-index`, the path
    `BRIEF_TOOL` already uses for `project-brief`. Measured in `agent-canvas` through the NFS mount
    2026-09-22: cold build kontrl 1.35 s / 813 files / 3,974 symbols, pie-js 0.80 s / 205 files /
    9,742 symbols. Warm queries: `like` 98 ms, `file` 101 ms, `where` 0.9-1.6 s (it also scans for
    references so the room never needs a second call). `where tariffAllows` on kontrl returns 649
    characters - the definition, its class, its signature and the 50 referencing lines in 22 files,
    summarised - in place of what was 3 to 5 grep-plus-ranged-read steps."
  - "**Nothing tells a room it is there.** `review-server`'s `DISPATCH_BRIEF` / `DISPATCH_NOTES` are
    the only channel by which a dispatched room learns what tools exist, and neither mentions
    `code-index`. `grep -c code-index devtools-stacks/host-scripts/review-server` -> 0. A tool a room
    is not told about is a tool no room will use: room 902c23b8 had `rg` at `/usr/local/bin/rg` and
    ran `grep` 84 times."
acceptance: >
  `grep -c code-index devtools-stacks/host-scripts/review-server` is non-zero, the text below appears
  in the dispatched brief, and the next room dispatched after the change shows at least one
  `code-index` call in its event stream.
status: done
outcome: "fixed by commit 8a56319 (archive: «rooms are told about code-index, and thirty steps is now a fair ask») (2026-09-22, 'rooms are told about code-index, and thirty steps is now
  a fair ask'), which adds exactly this file's proposed text to DISPATCH_NOTES, verified at install time
  (brief renders with all five keys, zero bare %, review-server md5 ae30f0da repo == host) and proven
  retroactively against room 902c23b8's three real queries, each collapsing to one code-index call.
  Re-read origin/main 2026-09-27: devtools-stacks/host-scripts/review-server still carries 8 references
  to code-index. Two of three acceptance clauses read directly (non-zero grep, text in the brief); the
  third (a live dispatched room's event stream showing a code-index call) was not captured in the
  commit and this session has no route to a live room's events - five days of normal dispatch since
  make it very likely met, but that specific trace is not verified today, which is why this outcome
  names the gap rather than asserting it."
---

# Rooms are not told that `code-index` exists

## What to change

Add the block below to `DISPATCH_NOTES` in `devtools-stacks/host-scripts/review-server` - the notes,
not the brief, because it is a fact about how things run here rather than about this task. Place it
next to the existing `file_editor` / serverkit tool lines, before the "Nobody is going to answer you"
paragraph.

The text is written to be pasted as-is. It names the verbs, when to reach for it, and its limits -
the limits matter, because a room that trusts an index past what it covers loses more steps than it
saved.

```
* `/workspace/.tools/code-index` answers "where is this, who uses it, what does this file define" in
  ONE call instead of three to five greps and ranged reads. It builds its own index of the tree you
  are working in the first time you call it - about a second - and re-reads only the files that have
  changed since, so it keeps up with your own edits. Run it from the project directory, or pass
  `--path <dir>`.

    code-index where <name>      every definition: path:line, kind, enclosing class, the signature
                                 line, AND a summary of which files reference it. One call, no
                                 follow-up needed.
    code-index callers <name>    every referencing line, path:line with the line's text, by file.
    code-index file <path>...    what a file defines, without reading it. A bare basename works and
                                 lists every file it matches, so it replaces `ls` + `cat` too.
    code-index like <pattern>    prefix, glob or regex over symbol names, for when you know
                                 `handleTariff...` but not the exact name.
    code-index stat              what is indexed, how old it is, and which parser read what.

  Reach for it BEFORE grep whenever the question is about a name or a file. Keep using `rg` for
  free text - an error message, a route string, a piece of copy - which an index of names cannot
  hold.

  Its honest limits, so you know when to stop trusting it: PHP, JS, TS and Python come from
  universal-ctags; Vue SFC and Blade come from a regex extractor, and so do TypeScript class methods,
  which this ctags build does not emit. JSON, XML, Markdown, CSS and HTML are not indexed at all.
  Neither parser is a compiler: names built at runtime - a variable method call, `__call`, `define()`
  from a variable, an object key assigned later - are invisible to both, and so is anything under
  `vendor/`, `node_modules/`, `dist/`, `public/`. "not found" from it means "not in the index", and
  it tells you so and prints what it covers; it never means the thing does not exist. The filesystem
  is the authority - if you believe a name is real and `code-index` disagrees, `rg` for it.
```

## Why this is worth a step of yours

One query that answers "where is X, who calls it, what does this file define" replaces three to five
grep-plus-ranged-read steps, and each step saved is ~50k input tokens not re-sent. The three queries
room 902c23b8 actually ran were re-run against `components/pie-js` through this tool and each was
answered in a single call - see the report on `code-index` for the step counts.

## Not in scope

`bridge.py` and `review-server` are otherwise untouched. `code-index` itself needs no change to be
wired: it is already installed, already executable from the sandbox, and finds its ctags without any
configuration.
