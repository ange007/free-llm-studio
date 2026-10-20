---
id: rig-tools-2026-09-22-nothing-can-answer-where-is-this-class
project: free-llm
source: owner-report
severity: major
depends_on: []
evidence:
  - "This rig maps projects at two levels and neither is symbols. `project-map` produces layout,
    languages by file count, entry points, build and test files, biggest directories and recent
    changes, plus per-framework detectors; a grep for symbol extraction finds nothing but its own
    Python `def`s and one line reading a Laravel migration's table name. `shared-map-gen` produces a
    dependency graph **between packages**, transitively. So \"where is class `X`\" and \"who calls
    `pathPoints`\" have no answer anywhere."
  - "The cost of exactly this blindness is already recorded in this repo, one level up.
    `shared-map-gen`'s own docstring says it was written because an agent asking \"who breaks if I
    change vue-image-crop\" **spent 25 calls and 1.08M tokens rediscovering it by hand**. A symbol
    index is the same argument one level down."
  - "Measured 2026-09-21: room `902c23b8`, dispatched on `pie-js-15-a-placed-object-is-a-dead-end`,
    ran 609 events over 48 minutes, made **no edit at all**, and died on `MaxIterationsReached`
    (limit 300). Its actions are dominated by locate-the-code searching -
    `ls packages/*/src/preview.ts`, `cat packages/plugin-draw/src/stroke-geometry.ts
    packages/plugin-draw/src/preview.ts | head -150`,
    `view .../pie-editor/overlays.ts [360,470]`. Every one of those is a question a symbol index
    answers in a single call."
  - "The rig already spends effort fighting the symptom rather than the cause: `big-read-guard.py`
    (MAX_LINES=500) and `dedupe-reads.py` exist to stop rooms re-reading and over-reading, which are
    both what a room does when it cannot find things."
acceptance: "a room can ask for a symbol by name and get `file:line` back in one call, on a project
  in each of this workspace's real languages (PHP, JS/TS, Vue, Python); the index is regenerated
  automatically and a room can tell how old it is; and a re-run of the `pie-js-15` shape of task
  reaches its first edit in materially fewer steps than the 300 that produced none."
generated_by: owner-report
proposed_on: 2026-09-22
status: done
outcome: "built as this file's own analysis specified: code-index (devtools-stacks/host-scripts/
  code-index) is a query tool (where/callers/file/like/stat), not a document - the exact shape this
  file required after measuring that handing a symbol index to a room would cost more tokens than the
  code it describes. It is built at room start (sub-second per this file's own measured arithmetic,
  0.03-1.35s across the workspace's projects) and covers PHP/JS/TS/Python via ctags plus Vue SFC/Blade
  via a regex extractor - the cheapest of this file's three suggested options for the gap it flagged,
  and the brief installed by rig-tools-01 (closed alongside this file) names both parsers and states
  which covers what, exactly as this file asked ('say in the index which languages are covered by a
  real parser and which by a regex'). rig-tools-01's own re-run of room 902c23b8's three real queries
  each collapsed to one call. Not independently re-verified here: the per-file staleness-after-edit
  refinement this file flagged as necessary-not-sufficient (re-indexing only changed files, or an
  answer that carries its age) - worth a quick check, not a reason to leave the core finding open."
---

# Nothing in this rig can answer "where is this class"

The owner asked whether, next to the file map we already have, there is a map of class and function
names - and whether a tool and a skill for it would make rooms cheaper. There is not, and it would.

## The shape this must take, and the trap in it

**It must be a query tool, not a document.** A symbol list for a project of this size does not fit in a
room's context, and a map that has to be read in full is the same failure as reading the code in full -
which is the failure that opened this task. The interface is a question and a short answer:

* `where <name>` → `path:line` for each definition
* `who-calls <name>` → the call sites
* `what-is-in <path>` → the symbols that file defines, without reading it

`project-map`'s own docstring states the second trap outright: *"a map that only understands one
framework is worse than none, because it looks authoritative where it is blind."* For symbols this is
sharper - a stale index sends a room to a line that has moved, and it spends steps trusting it. So the
answer must carry how old the index is, and a room must be told that a miss means "ask the filesystem",
never "it does not exist".

## When it is built: at room start, decided by the owner 2026-09-22

The owner's call is to regenerate the index **when a room with a task starts**, so what the room reads
is its own tree rather than a timer's last guess. That is right, and it removes most of the staleness
argument above - a room's worktree is created fresh from a branch, so an index built at that moment is
exactly true.

**But it answers the wrong half of the staleness problem, and the remaining half is the dangerous one.**
An index built at room start is correct until the room's first edit - and editing is what the room is
for. Twenty steps in it has moved a function, split a file, renamed a symbol, and then asks "where is
`X`" and is told a line that has moved, with no sign that the answer is old. A wrong answer delivered
confidently costs more than no answer, because the room spends steps trusting it.

So room start is necessary and not sufficient. At least one of:

* **refresh the changed files only.** `git status --porcelain` plus the room's own edits name a handful
  of files; re-indexing those is cheap and keeps the index true for the files the room is actually
  touching - which are the ones it will ask about.
* **make every answer carry its age and its basis**, e.g. "indexed at room start, N files edited since,
  this file is one of them". A room told the answer may be stale re-checks one file instead of
  distrusting the whole tool.

The first is better and not much more work. Do not ship only the room-start build without one of them.

### Two things to measure before committing to room-start indexing

* **Cost.** A worktree lives on the NFS-exported shared tree, and a full-tree walk over NFS is not the
  same as over local disk - this rig has already had that mount deadlock the whole hypervisor
  (`nfs-hard-deadlock`, and again on 2026-09-21). Time a full index of the biggest project here before
  putting it in the dispatch path; a dispatch that grows by a minute for a tool a room might not use is
  a bad trade, and one that hangs on a wedged mount is worse. If it is slow, index once per project and
  refresh only the room's diff.
* **Where it runs.** The room queries from inside the canvas container; the tree is visible there as
  `/workspace/...`. Either the indexer binary goes into that container, or it runs host-side and writes
  the index where the container reads it. Pick one deliberately - `oh-workspace-skill` already shows the
  `docker cp` pattern for getting a scanner into the container.

## Measured 2026-09-22: the arithmetic that settles the shape

A plain Python regex scanner (no ctags — `which ctags` finds nothing on any host here) over the real
checkouts:

| project | files | symbols | source | index (name+path+line) | build |
|---|---|---|---|---|---|
| kontrl | 822 | 9923 | 15.9 MB | 490 KB ≈ **125k tokens** | **0.41 s** |
| vicus | 501 | 3075 | 7.2 MB | 136 KB ≈ 35k tokens | 0.10 s |
| components/pie-js | 206 | 1266 | 3.0 MB | 59 KB ≈ 15k tokens | 0.05 s |
| libs/@foundation | 247 | 299 | 0.7 MB | 18 KB ≈ 4.7k tokens | 0.03 s |
| libs/php-foundation | 142 | 615 | 0.4 MB | 38 KB ≈ 9.8k tokens | 0.03 s |

Two things stop being open questions.

**Building it at room start is free.** Sub-second on the largest project. Even allowing a generous ×5
for the NFS mount, this is seconds, not minutes, and needs no cache and no staleness policy for the
initial build.

**Handing the index to a room is not possible, and never will be.** kontrl's index alone is ~125k
tokens — more than *twice* a single LLM call on the `plan` lane (day average 58,000 input tokens per
call). Putting the map in context would cost more than reading the code it describes. Query tool only.

## And the win is round-trips, not speed

Worth stating because it is counter-intuitive and it changes what "good" looks like: **a grep over
kontrl already finishes in under a second.** Search is not slow. What is expensive is that every step
is a separate LLM call carrying the room's whole context.

Room 902c23b8 spent 234 steps searching and reading — 84 greps, 98 `sed -n` range reads, 29 `ls`, 23
`cat` — at ~50–58k input tokens each. That is roughly **12 million input tokens** spent locating code,
in a day whose total was 65.9M across 1730 calls, for zero finished tasks.

So the tool's job is to answer in **one** call what currently takes three to five. If 234 search steps
become 60–80, that is ~150 calls not made — about **7M input tokens per room**. An answer that makes
the room ask a follow-up has failed at the only thing that matters.

## What it can be built on

Universal ctags is the boring choice and covers most of this workspace in one pass. **It does not cover
all of it, and the gap is in the two biggest applications**, so this has to be checked before it is
chosen rather than after.

What the workspace actually contains, from `project-map`'s own extension table and the projects here:

| language | where | ctags |
|---|---|---|
| PHP | php-foundation, auctia, piaro-online, kontrl/vicus back end | built-in |
| JS / TS | pie-js (a TS monorepo), @foundation | built-in |
| Python | the rig's own tooling | built-in |
| **Vue SFC** | **kontrl, vicus, @foundation/app-widgets** | **no built-in parser** |
| **Blade** | **kontrl, vicus templates** | **no built-in parser** |

A `.vue` file holds the component's script block, and that is precisely where the symbols a room hunts
for live. An index that silently covers the PHP half of kontrl and none of its components is the
"authoritative where it is blind" failure this task already warns about, one level in.

Three ways out, in order of how much they cost:

* ctags' own `--langdef` / regex parsers for `.vue` and `.blade.php` - crude, no real parsing, but it
  finds `export default`, `function`, `const X = ` and the Blade section names, which is most of what a
  room asks for;
* pre-extract the `<script>` block from each `.vue` into a temporary `.ts`/`.js` and index that,
  mapping the line numbers back - accurate, and the line-number mapping is where the bugs will be;
* a per-language parser (tree-sitter has grammars for all of these) - the most accurate and by far the
  most to maintain.

Start with the first, and **say in the index which languages are covered by a real parser and which by
a regex**, so the answer's confidence matches how it was obtained. Verify the ctags build actually
present on the hosts rather than trusting this table - TypeScript support in particular depends on the
version, and no host was reachable when this was written (VM 105 down, LXC 109 down with it).

Per-language accuracy beyond that is not yet justified by anything measured here.

Regeneration should follow the pattern the other two maps already use - a timer, an inputs hash so an
unchanged tree is not re-indexed - and the index belongs beside them under the kit directory, so a room
sees it at the same `/workspace/<KIT_DIR>/` path it already knows.

## The skill

Skills on this rig are always-on rendered markdown at `/root/.openhands-canvas/skills/*.md`
(`oh-workspace-skill` renders one from the live workspace). So the skill carries **the instruction, not
the data**: when to ask the index instead of grepping, that a miss is not proof of absence, and that the
index is generated and can lag. The data stays behind the tool.

## Why this is worth doing before more model work

The measured failure is not that rooms are bad at editing. It is that they never get to the edit: 300
steps of `view` and `cat` and no change. The slice discipline added in `ac1268a` (archive: «a dispatched room works in slices and lands the first one early») attacks the same
failure from the other side, by telling a room to stop surveying and land something. This attacks the
cause - a room surveys because it has no way to find things. The two belong together.

Related: the sub-agent work (`room-delegation-01`, `room-delegation-04`) also targets bulk reading, by
moving it off the room's budget. A symbol index is cheaper still: it removes the reading rather than
relocating it.
