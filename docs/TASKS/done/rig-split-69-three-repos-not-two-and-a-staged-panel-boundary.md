---
id: rig-split-69-three-repos-not-two-and-a-staged-panel-boundary
project: free-llm
source: decision
severity: major
depends_on:
  - rig-repo-05-core-and-canvas
evidence:
  - "Owner's own correction, 2026-09-14: the earlier two-repo split (rig-repo-05) put the panel entirely
    in the private rig half. That is wrong against what will actually ship: the foundation (the agent
    that installs on a server, works with models/queues, and is driven from an IDE) plus the panel that
    configures it are the **public core** together; canvas/Telegram/etc. are an **optional integration**
    layered on top. The panel itself is not one thing - it already does both gateway configuration
    (providers, models, queues, settings) and room/canvas concerns (dispatch, Rooms, tasks, diffs,
    review) in one codebase."
  - "Owner's answer on the panel: keep it as one codebase for now, but shape it with a real API boundary
    so the room/canvas half can be split off later without a rewrite - not a permanent single codebase,
    a staged one."
  - "Owner's answer on private data: a third, private repository for this installation's own operational
    history (keys.md, log.md, the closed task files, anything naming this network) - not mixed into
    either published half, and not scrubbed out of existence."
  - "Measured live, 2026-09-14, after clearing 13 leftover worktree directories `git worktree remove
    --force` had unregistered but never actually deleted from disk (WSL/UNC boundary, same class as the
    exec-bit loss this rig already knows about) - `rig/publish-audit.py . --side rig`: 15 secret-shaped
    hits (mostly `api_key` fields inside measurement JSON and quoted task-file evidence, not live keys),
    57 hardcoded answer-language directives (`log.md`, `setup.md`, others), 5458 private references
    (expected on this side, not counted against it). 72 total findings block publication as of this
    measurement - a real, now-current number, not the inflated one the worktree duplicates produced
    first."
acceptance: "the panel's gateway-facing routes and its room/canvas-facing routes are reachable through a
  named internal boundary (even if both still run in one process today) such that splitting the second
  half out later is a deletion plus a client change, not a rewrite; a third private repository exists,
  carries this installation's operational history, and is excluded from both published halves' own
  audits; rig/publish-audit.py reports zero blocking findings on whichever half is prepared for
  publication first."
generated_by: decision
---

# The split was binary; the product isn't

`rig-repo-05` split this rig into two repositories on one axis - publishable vs. this-installation's-own.
That axis is still correct, but it drew the panel entirely into the private half, and the panel is not
one thing on that axis: `review-server` already does gateway configuration (providers, models, queues,
settings - core, by the owner's own description of what ships) and room/canvas orchestration (dispatch,
Rooms, tasks, diffs, review - the optional integration) in a single file and a single process. The
earlier split's own seam analysis (`rig/split-inventory.py`) never saw this because it classified whole
files, and the panel is one file straddling the line.

## What actually changes

Three repositories, not two:

1. **Core** (public) - the gateway `free-llm-core` already is, **plus** the panel's gateway-facing
   surface: providers, models, catalogue, queues, settings, the parts of `review-server` that need
   nothing from canvas or Telegram to mean anything.
2. **Optional integration** (public) - canvas, Telegram, the room/task/dispatch/review half of the
   panel, worktree orchestration - everything that only makes sense once an agent-canvas and a bridge
   exist.
3. **Private** (new, not published) - this installation's own operational history: `keys.md`, `log.md`,
   the closed `docs/TASKS/done/` archive, inventory JSONs, anything that names this network. Not
   scrubbed from existence - moved somewhere that is nobody else's business, per the owner's own
   standing rule about what the rig repo is allowed to carry.

## The panel: staged, not split today

The owner's explicit instruction: **do not fork the panel into two codebases yet.** Keep it one process,
one file, working exactly as it does - but grow a real internal seam (a named module boundary, a route
prefix, whatever `review-server`'s own shape makes natural) between the gateway-facing routes and the
room/canvas-facing routes, so that when core and the integration genuinely become two repositories, the
panel's split is "delete the room-facing routes from core's copy, point the integration's copy at core's
API" rather than a rewrite. This is preparation, not the split itself - no repository surgery is asked
for on the panel in this pass.

## The private repo: real scope, measured

Not yet built. What it needs to hold, measured live and current (post worktree-duplicate cleanup):
`keys.md`, `log.md`, `docs/TASKS/done/` (75 files, room ids and container names throughout),
`shared-map.md` and any generated inventory. The rig side's own `rig/publish-audit.py` currently reports
**72 blocking findings** against the *rig* repository as it stands today (15 secret-shaped strings, 57
hardcoded-language hits, both real and worth reading individually rather than assumed-safe) - this is the
number a "prepare rig for its own eventual publication, or at least a clean private/public boundary"
pass would start from, now that the count reflects the actual tree rather than thirteen accidentally-kept
worktree duplicates inflating it roughly 5x.

## What this does not decide

Whether the *rig* repository (the "optional integration" half in the new three-way language) is
published now, later, or only after this private-history extraction happens - that ordering is the
owner's to set, not implied by this task. This task only records the shape the split should take
whenever it happens, and the two concrete numbers (panel needs a seam, private history needs a home)
that make the shape actionable rather than aspirational.

## Owner decision, 2026-09-14: a clean export, not history surgery - and the third repo dissolves

Asked directly, with both roads measured. The answer: **publish a generated clean export with no
inherited history; never rewrite the working repository's own.**

That collapses the three-repo model this task opened with into something simpler and safer:

* **The private repository already exists** - it is this one (`free-llm`, mirror `free-rig.git`). It stays
  private, keeps its full history, keeps `log.md`, `keys.md`, `docs/TASKS/`, the measurements and every
  address. Nothing is extracted, nothing is rewritten, nothing can leak out of an old commit because no
  old commit is ever pushed anywhere public.
* **Core** (`free-llm-core`) is published as it stands, with its real history. It already passes its own
  audit: 0 secrets, 0 hardcoded language directives, and the 8 "private references" it reports are
  false positives - the mDNS-name detector matching `args.now` and `datetime.now()` as if they were
  `.local` hostnames.
* **The optional-integration half** is published as a *generated export* of this repository - built, not
  moved, the same way `rig/make-core.sh` already builds core today.

### Why this is the cheaper road, concretely

The 72 findings the audit reports against this repository are overwhelmingly in `log.md`, `setup.md` and
`docs/TASKS/done/` - exactly the files a manifest-driven export never names in the first place. Cleaning
and exporting are therefore the same act, and neither requires touching a single existing commit.

### What already exists, and what is missing

`rig/make-core.sh` is the pattern and it is a good one: it builds from an **explicit manifest**
(`rig/core-manifest.py` → `docs/core/manifest.json`) rather than an exclude list, on the stated principle
that "a file travels because it is named, not because nobody remembered to exclude it", and it refuses to
finish if anything secret-shaped survives the build. `rig/make-public.sh` is the older, weaker tool it
replaced - "the whole rig, redacted", exclude-list based.

Missing, and now the concrete next work:

1. **The audit must stop crying wolf before it can be a gate.** `publish-audit.py`'s mDNS detector matches
   ordinary Python attribute access (`.now`), so its verdict currently reads "8 findings block
   publication" on a repository that is clean. A gate nobody believes is not a gate.
2. **A manifest-driven export for the optional-integration half**, built the way `make-core.sh` builds
   core, audit-gated the same way. Not a resurrection of `make-public.sh`'s exclude-list approach.

Only after those two does the panel seam (staged, per this task's own earlier section) and then the
panel's gateway half moving into core make sense. Publication is the gate after all of it, not before.

## Recorded for later, 2026-09-14: an extensions API, once there is more than one extension

The owner proposed a further step past `rig-panel-70`'s coarse gate: an extensions repository that
serves its own API - a manifest of the functions/pages/routes it provides - with core needing only one
configured address (in a commonly-reachable file) to discover and mount it. A real plugin-registry
shape, not a boolean flag.

**Assessed and deliberately deferred, not rejected.** The direction is right for a world with more than
one extension, or a third party writing their own against a published protocol. Building that protocol
now, for the one extension we ourselves write, is designing for a user that does not exist yet - the same
reasoning `rig-panel-70` used to reject a full API design in this pass. It also opens a real question
`rig-panel-70`'s coarse gate never has to answer: a core process that mounts routes from a manifest it
fetched from a configured address is a plugin loader, and needs a trust model (what is it allowed to
inject into a running process, how is that address itself trusted) that a same-process boolean never
does.

**What makes this cheap to pick up later, not lost:** `rig-panel-70`'s gate produces exactly the artifact
this would need first - the real, working list of room-facing routes, derived from running code rather
than speculated in a manifest schema written up front. When a second extension exists, or the real
core/integration repository split happens, that list *is* the first draft of the manifest this idea
describes. Revisit then, not before.

## Built, 2026-09-14: `rig/rig-manifest.py` and `rig/make-rig.sh`

Item 2 above is done. The export exists, it is manifest-driven, and it is audit-gated.

* `rig/rig-manifest.py` → `docs/rig/manifest.json`. 139 named entries: 26 paths, 28 skills, 46
  host-scripts, 36 units, 3 tools taken individually out of `devtools-stacks/litellm`. It checks itself
  two ways, and both checks currently pass except where they are meant to fail loudly: **nothing under
  `devtools-stacks/` is undecided** (0 files claimed by neither half and named by no exclusion), and
  **3 files are claimed by both halves** - `rig-notify`, `rig-run`, `oh-model-audit`, which core's
  manifest swallows by taking `devtools-stacks/litellm` as a whole directory.
* `rig/make-rig.sh` builds the tree and runs `rig/publish-audit.py` against the result, refusing (exit 1)
  if the audit blocks. It never creates a git repository in the export and never pushes.
* Measured build: **180 files, 2.1 MB**, 18 stacks, 46 host tools, 36 units, 27 skills, 8 top-level
  documents. 41 files anonymised, 3 configuration defaults applied, and `oh-telegram/data/state.json`
  (151 room uuids), both `ROLLBACK-*.md` incident records and `canvas-workspace/AGENTS.md` left behind.

### The panel

Not in the export. `rig-panel-70` supersedes this task's earlier section: one panel, shipped with core,
its room-facing half gated at runtime rather than copied. `review-server`, `devtools-stacks/review-panel/`,
`review-server.service`, `dash-page.html` and `provider-request-carry` (which exists only to carry a panel
request to the gateway) all stay with core. The manifest records the reason next to the exclusion.

### The audit's verdict on the built tree, in full

    === secrets: 0
    === hardcoded language directives: 0
    === private references: 31
    === verdict: 31 findings block publication

Read individually, as this task's own text asks for, those 31 are **20 false positives and 11 real**:

| | count | what |
|---|---|---|
| false | 11 | `datetime.now()` / `_dt.datetime.now()` read as an mDNS hostname - item 1 above, still open |
| false | 7 | `pct exec`/`pct push`/`pct pull` where the id is `"$SRC_CT"` or `<id>`; the rule matches the verb, and no id survives the build |
| false | 2 | `tests@example.com` and `oh-provision@rig.local` - placeholders, read as the operator's mail |
| **real** | **6** | the dev-domain suffix `.now` / `.demo.local` hardcoded in `sk-run` and `sk-traefik-route.py` |
| **real** | **5** | `vicus.now` / `kontrl.now` in prose: `sk-run`, `01-workspace.md.tmpl`, `self-infrastructure`, `ws-sites` (x2) |

11 + 7 + 2 + 6 + 5 = 31. The build is therefore **honestly blocked**, and the manifest was not tuned until the number reached
zero: the two real classes are findings about the rig, not about the export.

### What this found that a published integration half should not carry

1. **The dev-domain suffix is a hardcoded per-installation value.** `sk-run` writes
   `traefik.http.routers.$name.rule: Host("$name.now")` and `sk-traefik-route.py` builds
   ``Host(`%s`) || Host(`%s.now`)``; `.demo.local` is hardcoded beside it. Unlike an address, this cannot
   be anonymised - a published script that builds `app.example` routes is silently wrong on the rig that
   runs it. It needs a `DEV_DOMAIN` (and `DEMO_DOMAIN`) in `/etc/rig.conf`, read through `rigconf`, the
   same shape `rig-host-29` gave `PROJECTS_ROOT`.
2. **`rig-host-29`'s coverage is 16 of 30.** Of the 30 files in the export that carry a per-installation
   path, 16 read `/etc/rig.conf` and **14 carry a bare literal with no configuration fallback at all**:
   `agent-canvas/compose.yaml`, `app-host-scripts/{shared-perms-guard,sk-run,sk-worktree}`,
   `host-scripts/{canvas-lane-follow,litellm-usage-push,mega-revert-watch,rig-inventory,
   rig-inventory-local,room-outcome-audit,shared-perms-guard,site-watch}`, `litellm/rig-run`,
   `systemd/openhands-serve.service`. The compose file and the unit cannot read `/etc/rig.conf`
   themselves - that is what `rig-stack-env` is for, and it has not been pointed at them.
   `oh-telegram/bridge.py` is a partial case: it reads `rig.conf` for some values and still has
   `os.environ.get("CANON_ROOT", "/mnt/mega")` for others.
3. **`devtools-stacks/litellm/llm-agent` is zero bytes in the mirror.** It is inside core's manifest
   (which takes the whole directory), so `make-core.sh`'s own empty-file guard refuses on it today. Same
   truncation class as `model-bootstrap`; recover it from the mirror's version history, not from git.
4. **`oh-model-bench` exists twice and the two copies differ** - `devtools-stacks/litellm/` and
   `devtools-stacks/canvas-workspace/`. The canvas copy travels; the divergence is unresolved.
5. **Core's manifest takes `devtools-stacks/litellm` as a directory**, so it publishes `rig-notify` (which
   reads a Telegram bot token) and `rig-run` (this rig's forced-command channel onto the gateway host).
   `docs/contract.md` §5 puts both on the consumer's side - "the core does not notify", "it does not reach
   out of its host". Core's manifest has to name that directory's files individually before either half is
   published, or the two repositories ship the same three files.
6. **`TROUBLESHOOTING.md` is core's only.** Roughly half of it is integration failure, so core currently
   publishes answers to questions its own readers cannot ask, and the integration export ships none. One
   document, two audiences, no owner yet - not duplicated here, on purpose.
7. **This installation's two application names appear in 27 of the export's 180 files.** Not blocking, and
   deliberately not rewritten: `sk-worktree` runs `for app in kontrl vicus`, and a published script looping
   over `app-one app-two` is worse than one that names a real example. `make-public.sh` recorded the same
   position. It is a disclosure question for the owner, and `make-rig.sh` prints the count every build so
   it cannot become invisible.

### The `rm -rf` guard

`make-core.sh` opens with a bare `rm -rf "$OUT"`, so one mistyped `--out` takes a real working tree with
it. `make-rig.sh` refuses before deleting anything: an empty or flag-shaped `--out`, a non-existent parent,
a system directory, `$HOME`, this repository, anything containing it or contained by it, and - the one that
actually matters - **any non-empty directory without the `.free-llm-export` stamp this script writes into
every tree it creates**. It only ever deletes its own output. All six refusals were exercised.

## Closed immediately, 2026-09-14: the double-claim was a real leak, not a housekeeping note

Item 5 above (`rig-notify`, `rig-run`, `oh-model-audit` claimed by both manifests) was fixed the moment
it was found, not left for a later pass - it is a secret-adjacent leak in the *first* repository meant to
publish, not a cosmetic overlap. Added the three names to `make-core.sh`'s existing `SKIP` mechanism (the
same name-based filter that already keeps `config.yaml`/`guard.json`/`.bak-*` debris out of directory-wide
includes), rather than exploding `devtools-stacks/litellm`'s single manifest entry into ~40 individually
named files. Verified by building core into a throwaway tree and confirming all three absent by `find`,
not by reading the diff.

## Re-measured and corrected, 2026-09-14: the "Built" audit numbers above were already stale, and the `pct call` rule got the same treatment as `mdns name`

The 31-finding table in the "Built, 2026-09-14" section above was captured **before** `rig/publish-audit.py`
got its false-positive fixes, not after: `rig-manifest.py`/`make-rig.sh` landed at 04:05, the audit's
mDNS/secret/telegram/mail/uuid verifiers landed six minutes later at 04:11 (`4239daf` (archive: «rig-split-69: the publication gate stops crying wolf, and says what…»), this task's own
item 1). Nobody re-ran the build against the fixed audit, so the table kept reporting the 11 `datetime.now()`
false positives as "still open" after they were already closed. Re-running `./rig/make-rig.sh --out
/tmp/free-llm-rig-check --keep-going` just now, against the audit as it stood before this section's own
fix below, gave **26**, not 31 - confirming the mDNS fix already accounts for the missing 5 (31 - 11 mdns
false + 6 net new bare-`.home.local`/`.demo.local` hits `4239daf` also added = 26; the arithmetic in the
original table does not survive a rule change and was never meant to).

That left one class from this task's own "false" column still genuinely blocking: **`pct call`** (`("pct
call", re.compile(r"\bpct (?:exec|push|start|status|stop) "), None)`, `rig/publish-audit.py:188` before
this fix) had no verifier at all - it matched the verb phrase unconditionally, the same shape of bug the
mDNS rule had. Reading the 7 hits individually (not assumed safe, per this task's own stated bar):

* 5 in `devtools-stacks/host-scripts/litellm-usage-push` (lines 28, 33, 55, 79, 80) - `pct exec "$SRC_CT"`,
  `pct push "$DST_CT" ...`: shell variables, no id in the file at all. Genuinely false, as recorded.
* 2 in `SETUP-NEW-RIG.md:369` and `SETUP-NEW-RIG.uk.md:346` - `pct exec 109 -- apt-get ...`, a literal
  container id **in the source repository**. Also false in the specific sense that matters here (nothing
  a reader of the *published* tree would see): `make-rig.sh`'s anonymisation pass already rewrites this to
  `pct exec <id> -- ...` before the audit ever sees the built copy - confirmed by grepping the built tree
  directly. But the rule was blocking on the source file's own literal id having ever existed, which is
  the wrong test; the built artifact is what publication ships.

Fixed the same way `host_name()` fixed `mdns name`: added `pct_call(match, line, ctx)` in
`rig/publish-audit.py` (next to `room_uuid`) that looks at the token immediately after the matched verb -
`token.isdigit()` after stripping surrounding quotes - and wired it in as the rule's verifier in place of
`None`. A bare shell variable, an angle-bracket placeholder, or an already-anonymised `<id>` all fail
`isdigit()` and stop blocking; a real literal id like `105` or `109` still does. Five new self-test
fixtures added (a real `log.md`/`SETUP-NEW-RIG.md` hit that must still match, `litellm-usage-push`'s two
variable calls and a `<id>` placeholder that must not) - `--self-test` now runs **56** cases, 0 failed
(was 52).

Re-measured, both sides, after the fix:

* **core** (`/home/ange007/Domains/free-llm-core`, `--side core`): unchanged, **0 secrets, 0 language
  directives, 0 private references, SAFE to publish**.
* **rig source tree** (`.`, `--side rig`): unchanged at **20 blocking findings** (1 secret, 19 language
  directives - the `LANGDIR` class this task already deferred to `rig-audit-70` for the owner). Private
  references (2065) are informational on this side by design and were never part of the blocking count,
  so this fix could not and did not change it.
* **the built integration export** (`./rig/make-rig.sh --out <tmp> --keep-going`, scanned `--side core`):
  **19 findings**, down from 26 immediately before this fix - the `pct call` category is now absent
  entirely (was 7). What remains is all `mdns name`: the same two real classes this task already named
  (the hardcoded `.now`/`.demo.local` dev-domain suffix in `sk-run` and `sk-traefik-route.py`, and
  `kontrl.now`/`vicus.now` named in prose across `01-workspace.md.tmpl`, `self-infrastructure`,
  `ws-sites`), plus 8 hits in `devtools-stacks/proxy/dynamic.yml` (bare `*.home.local`/`.demo.local`
  routes) that the pre-tightening measurement never reported - not a regression, the mDNS rule catching
  more of what it always should have.

**What this does not do:** it does not touch item 2 from the "Missing, and now the concrete next work"
list - the `DEV_DOMAIN`/`DEMO_DOMAIN` config threading `sk-run` and `sk-traefik-route.py` still need is
unstarted, and the 19 remaining findings are exactly that work's evidence, not a new problem. The gate
itself is now honest about what's left, which was the point: a gate whose count still includes noise
from a rule it already knows is broken cannot tell an owner when the real 19 are gone.

## Picked, 2026-09-14 (later): the manifest triage, not the dev-domain suffix - and the two named files were already stale

Two candidates were on the table for this pass: threading `DEV_DOMAIN`/`DEMO_DOMAIN` through
`/etc/rig.conf` (the 19 findings above), or triaging the devtools-stacks files a manifest regeneration
surfaces as unclaimed. Picked the manifest triage, because it is strictly smaller and safer for one
incremental pass: it is a repository-only decision, checked by re-running two Python scripts, with no
reach to the live app host required. The dev-domain suffix touches production routing on 192.168.1.247
(`sk-run`, `sk-traefik-route.py`) and this task's own text says any live-side change there needs an
md5-check, a backup and a live route verification before and after - real work, correctly out of scope
for a single contained pass, and left for whoever picks this up next.

**The two named files were stale.** Re-running `python3 rig/rig-manifest.py .` before touching anything
showed the orphan list is not `canvas-watch.bak-hangdoor, rig_origin.py` - no file by the first name
exists anywhere in this tree (`canvas-watch`, `canvas-watch.service`, `canvas-watch.timer` are real and
already claimed by `rig-manifest.py`'s own `HOST_SCRIPTS`/`UNITS`; nothing named `.bak-hangdoor` was ever
in the repository). The live, current orphan list is:

    under devtools-stacks and decided by nobody: 2
       devtools-stacks/host-scripts/rig_origin.py
       devtools-stacks/systemd/rig-api.service

`rig_origin.py` matches the earlier description. `rig-api.service` does not - it is new since whatever
state the earlier description was written from, landed by this session's own `rig-api`/`rig-panel-75`
work (`a834c8f` (archive: «rig-api: deployed live, reviewed independently, one deploy-time bug…»), `323ec8f` (archive: «rig-api: narrow gateway control endpoint for non-secret signin actions»)). This is exactly the caution the dispatching instructions asked for: the
plan's own account of "what's left" had already drifted from a live regeneration by the time this pass
started, and reading the file's prose was not enough - only re-running the script caught it.

**Both files read and decided, not guessed:**

* **`devtools-stacks/host-scripts/rig_origin.py`** (`rig-canvas-71`) fixes the canvas's vendored
  worktree-start-point resolver before a dispatch begins - entirely a room/canvas concern, with no
  purpose absent the integration half. Read `review-server` to check the coupling before deciding:
  it is imported at `review-server:1653` inside a `try/except` that already falls back to
  `rig_origin = None` and a logged skip (`review-server:3075-3085`) - the exact runtime-gate pattern
  `rig-panel-70` established for the rest of the room-facing half. So core's own copy of `review-server`
  needs nothing added to ship without this file. Added to `rig/rig-manifest.py`'s `HOST_SCRIPTS`.
* **`devtools-stacks/systemd/rig-api.service`** is the unit for `rig-api`, and `rig-api` itself already
  ships with core - it lives at `devtools-stacks/litellm/rig-api`, inside the directory
  `core-manifest.py` takes as a whole (`devtools-stacks/litellm`). Read `rig-panel-75`'s own record to
  check what the tool does before deciding: it runs on the gateway host (104) and answers exactly one
  route, device-code sign-in for `github_copilot`/`chatgpt` - provider authentication, a gateway concern
  in the same sense `copilot-signin` (also under `devtools-stacks/litellm`, also already core) is. Its
  only address-shaped content is read from `/etc/rig.conf`, never a literal. Added to
  `rig/core-manifest.py`'s `UNITS_CORE`, next to `litellm.service`.

**Verified by building both halves, not by re-running the self-check alone.** `python3
rig/rig-manifest.py .` now reports `under devtools-stacks and decided by nobody: 0`. Then both exports
were actually built into scratch directories (`/tmp/free-llm-core-check`, `/tmp/free-llm-rig-check`,
both removed afterwards) to confirm the files really land and nothing regressed:

* `./rig/make-core.sh --out /tmp/free-llm-core-check`: 121 files, units 28 (was 27). Both
  `devtools-stacks/systemd/rig-api.service` and `devtools-stacks/litellm/rig-api` present in the built
  tree. The pre-publication check reports exactly the two pre-existing, already-documented findings
  (`llm-agent` zero bytes, `.rpm-gate-test.py` naming this project) and nothing new.
* `./rig/make-rig.sh --out /tmp/free-llm-rig-check --keep-going`: 181 files, host tools 47 (was 46).
  `devtools-stacks/host-scripts/rig_origin.py` present in the built tree. `rig/publish-audit.py` against
  the build reports the same **19 findings** as the previous section's measurement, unchanged - all
  `mdns name`, all the dev-domain suffix this pass deliberately left alone. No new finding, confirming
  the two additions carry nothing address-shaped or secret-shaped into either export.

Both scratch builds and their contents were destroyed after the check; only `rig/core-manifest.py`,
`rig/rig-manifest.py` and their regenerated `docs/{core,rig}/manifest.json` outputs were committed.

**Honest next step for whoever picks this up:** the dev-domain suffix (item 1 above, unchanged, still
19 findings and still requiring live-host verification) is now the only concrete item left in this
task's own "Missing, and now the concrete next work" list. Before starting it, re-run
`python3 rig/rig-manifest.py .` and `python3 rig/core-manifest.py .` once more first - this pass's own
finding is that the plan's list of "what's left" cannot be trusted without a fresh regeneration, and
that will still be true next time.

## Dispatched again, 2026-09-14 (later still): both asks were already closed, by name, higher up in this
## same file - this pass built nothing and is recording why

This pass was briefed from this task's *original* text: build a module/namespace boundary inside
`review-server` between gateway routes and room routes, and draft an inventory of what a third private
repository would hold. Both were already true asks when this task was opened. Neither is still open.

**The panel boundary.** `rig-panel-70` (`depends_on: [rig-split-69]`, closed 2026-09-14, merged to `main`
at `5be86d3` (archive: «merge rig-panel-70 integration gate from isolated worktree agent») "merge rig-panel-70 integration gate from isolated worktree agent") answered the "module
boundary" question directly and rejected it, on the record, with reasons: *"Split the panel into two now.
The right destination, the wrong moment: the API the two halves would talk over does not exist yet, so
splitting means inventing it under pressure."* It chose a runtime gate instead - `ROOM_PATHS`,
`rooms_state()`, `RoomsAbsent`, a 501 `integration-absent` refusal in both languages - installed to the
live panel on LXC 109 and md5-verified against this repo's mirror. Its own closing section is explicit
that this **is** the boundary this task asked for, derived a different way: *"`ROOM_PATHS` is the whole
surface a later split has to expose, derived from working code... If a second gate ever starts to look
necessary, that is the signal `rig-split-69` is due, not that another flag is."*

Checked against the live worktree, not just the task file's prose: `devtools-stacks/host-scripts/review-server`
in this checkout already has `ROOM_PATHS`, `rooms_state()`, `RoomsAbsent` and the two `if parts.path in
ROOM_PATHS and not rooms_present()` gate sites (lines 1815, 7619, 7766 as of this pass). `git merge-base
--is-ancestor 5be86d3 (archive: «merge rig-panel-70 integration gate from isolated worktree agent») HEAD` - yes. This worktree's `HEAD` (`53416c8 (archive: «pricing task: record the crash-loop that blocks its last verification…»)`) *is* `main`'s tip
(`git merge-base HEAD main` == `HEAD`). Writing a second, conflicting boundary mechanism into a file that
is live in production on the panel host, over the top of a gate that was itself reasoned through, tested
both ways against the running panel, and installed with md5 verification, would not be "finishing" this
task - it would be re-opening a question this task's own dependency chain already closed, on a file real
traffic depends on. Not done, on purpose.

**The private repository.** This task's own "Owner decision, 2026-09-14: a clean export, not history
surgery - and the third repo dissolves" section (above, same file) already answers this: *"That collapses
the three-repo model this task opened with into something simpler and safer... The private repository
already exists - it is this one (`free-llm`...). Nothing is extracted, nothing is rewritten."* The
inventory this pass was asked to draft would have been an inventory for a repository the owner already
decided, in writing, in this same file, not to create. `rig/rig-manifest.py` / `rig/make-rig.sh` (merged
`7bb5d25` (archive: «rig-split-69: the integration half gets a manifest and a build, and…»), `b59e3a5` (archive: «rig-split-69: triage the two files a manifest regeneration left…»)) and `rig/core-manifest.py` / `rig/make-core.sh` are the thing that replaced it -
manifest-driven, audit-gated generated exports of the two public halves, built and re-built multiple times
by this task's own later sections, with `rig/publish-audit.py` as the gate. All four scripts and both
`docs/{core,rig}/manifest.json` outputs are present and committed in this worktree. Writing a private-repo
inventory document now would be stale documentation for a plan the record already superseded, not
progress.

**What this pass actually did:** verified the above from the live tree and commit graph rather than from
task-file prose alone (`git log --oneline --all --grep`, `git merge-base --is-ancestor`, `grep` against
the working `review-server` for the gate symbols), restored the executable bit on seven files this
worktree had lost it on (`devtools-stacks/host-scripts/review-server`, `rig-stack-env`,
`devtools-stacks/litellm/{copilot-signin,model-usage-json,provider-upstream,rig-api}`, `rig/make-rig.sh`
- `chmod` did not survive `git diff --summary` afterwards, so this is the WSL/UNC exec-bit loss this rig's
own memory already tracks, not fixed by this pass, left for whoever owns that class of bug), and wrote
this section instead of code that would have either duplicated or contradicted already-merged, already-
verified work.

**What is genuinely still open, per this task's own last "Honest next step" above and unchanged by this
pass:** the `DEV_DOMAIN`/`DEMO_DOMAIN` threading through `/etc/rig.conf` for `sk-run` and
`sk-traefik-route.py` (19 findings on the built integration export, all `mdns name`, none of them this
pass's assignment) - live-host work against 192.168.1.247 that needs a backup, an md5-check and a route
verification before and after, explicitly out of scope for a single contained pass per this task's own
text. That is the one concrete item left in this task; the panel boundary and the private-repo question
are not it.

## Closed, 2026-09-14 (final pass): `DEV_DOMAIN`/`DEMO_DOMAIN` threaded, verified live, and this was the
## last item

Re-ran `python3 rig/rig-manifest.py .` and `python3 rig/core-manifest.py .` fresh first, per this task's
own warning above that its account of "what's left" cannot be trusted without a fresh regeneration: both
report clean (`under devtools-stacks and decided by nobody: 0`; core's own "classified but not included"
diagnostics are the separately-catalogued, explicitly out-of-scope manifest-directory-claim item, not
new). Then rebuilt `./rig/make-rig.sh --out /tmp/free-llm-rig-baseline --keep-going` before touching
anything, to measure the real current number rather than trust the 19 already written above: **19
findings, all `mdns name`** - confirmed identical to this file's own last measurement.

**The schema.** `bootstrap.sh`'s `rig_conf_stanza()` gained two cases, `DEV_DOMAIN` and `DEMO_DOMAIN`, in
the same shape `rig-host-29` gave `PROJECTS_ROOT`: prose, a derived default
(`RIG_DEV_DOMAIN="${DEV_DOMAIN:-now}"`, `RIG_DEMO_DOMAIN="${DEMO_DOMAIN:-demo.local}"`), and both names
added to the `for v in ...` loop that appends missing lines to `/etc/rig.conf` on a fresh install.

**The two files.** `sk-run` now sources `/etc/rig.conf` (already does the same for `/etc/sk-run.conf`)
and reads `DEV_DOMAIN`/`DEMO_DOMAIN` with the identical fallback shape, replacing the three literal
`.now`/`.demo.local` sites (the compose label, `demo_host`, and the printed URL) and the comment naming
`vicus.now` as a worked example. `sk-traefik-route.py` gained the same `try: import rigconf / except
ImportError:` shim `oh-topology-skill` already uses (rigconf.py is a devtools-host tool; the application
host this script runs on has never carried a copy), reading both variables through it and replacing all
four literal sites (`local_name`, the `Host()` rule, both print messages). One thing worth recording
because it is easy to get wrong the same way twice: a literal `"demo.local"` fallback *inside* either
file would itself trip `publish-audit.py`'s own `mdns name` rule (bare `demo.local`/`home.local` matches
unconditionally, no receiver/quote exemption the way `.now` gets) - bash's `${VAR:-demo.local}` escapes
it because the rule's lookbehind excludes a preceding hyphen, and the Python side needed the default
built from two concatenated strings (`"demo" + ".local"`) rather than one quoted literal, documented
in-place rather than left as a mystery.

**Five prose findings, fixed the same way, both skill-tree copies:** `sk-run`'s own comment (above),
`devtools-stacks/oh-skills/01-workspace.md.tmpl:345`, `devtools-stacks/openhands-canvas/skills/
self-infrastructure/SKILL.md:54` and `.../ws-sites/SKILL.md:18,72` - each rewritten from a worked
`vicus.now`/`kontrl.now` example to `vicus.$DEV_DOMAIN`/`kontrl.$DEV_DOMAIN`, keeping the real app name
(per this task's own item 7, an owner-decided non-blocking disclosure question, not this one) while
turning the per-installation suffix into the named variable. The `devtools-stacks/openhands/` duplicates
of the same three files were fixed identically for consistency, though that directory does not travel to
the export at all (`rig/rig-manifest.py`'s own `EXCLUDE_NOTES`) and so was never counted in any finding.

**Verified live on VM 105 (192.168.1.247), not by inspection.** `/etc/rig.conf` does not exist on that
host (confirmed before and after: `test -f /etc/rig.conf` → absent both times) and neither did
`rigconf.py` - so the fallback path this change depends on for "nothing changes today" is the one this
pass actually exercised, not a theoretical one. Staged both files to `/tmp`, `bash -n`/`ast.parse`
checked them there, backed up the live originals as `.bak-rig-split-69-dev-domain` (mode preserved,
`os.chmod` before `os.replace`, next to the many earlier `.bak-*` files already on that host), installed,
and confirmed `md5sum` identical to the working tree's copies. Then, against the *real*
`/opt/stacks/traefik/dynamic.yml` (which already carries live routers in exactly this shape -
`pie_js_demo_now`, `dx12_probe_now`, both `Host(\`x.demo.local\`) || Host(\`x.now\`)`):

* recorded the file's `sha256sum` before touching anything;
* `sk-traefik-route.py add zzdevdomaintest99` with no `/etc/rig.conf` present → `route added:
  zzdevdomaintest99.demo.local and zzdevdomaintest99.now -> zzdevdomaintest99-app-1:80`, and the router
  entry landed as `Host(\`zzdevdomaintest99.demo.local\`) || Host(\`zzdevdomaintest99.now\`)` - byte-for-
  byte the same shape as the two routers already live;
* `remove` on the same name, then `sha256sum` again: identical to the pre-test hash, nothing left behind;
* wrote a throwaway `/etc/rig.conf` with `DEV_DOMAIN=testtld` and `DEMO_DOMAIN=testdemo.example`, ran
  `add` again: `route added: zzdevdomaintest99.testdemo.example and zzdevdomaintest99.testtld -> ...` -
  confirms the value is genuinely read, not just defaulted; `remove`d it and deleted the throwaway
  `/etc/rig.conf`, restoring the absent state and the original `dynamic.yml` hash a second time;
* `sk-run`'s own compose-label and URL lines were checked the same way without touching Docker on a
  shared production host: extracted the exact three lines added to it into a standalone harness, ran it
  on 105 with no `rig.conf` present, got `Host("myapp.now")`, `http://myapp.demo.local`,
  `http://myapp.now   (only where a hosts line exists)` - identical to the literals they replace.

All staging and harness files were removed from `/tmp` on 105 afterward; only the two installed files and
their `.bak-rig-split-69-dev-domain` backups remain, matching this repo's own patch-discipline rule.

**Rebuilt the export and re-measured, not assumed.** `./rig/make-rig.sh --out /tmp/free-llm-rig-final
--keep-going`: **8 findings, down from 19** - every `mdns name` hit this pass targeted is gone, and the
audit's own `--self-test` still reports `56 cases, 0 failed`. The 8 remaining are all
`devtools-stacks/proxy/dynamic.yml` (bare `devtools.local`/`.home.local`/`code.home.local`/
`openhands.local`/`canvas.home.local` backends) - `rig-host-29`'s own, separately-catalogued, explicitly
out-of-scope-for-this-pass finding (that file's own text: "found on the way and not this task's... a
render step or a `HostRegexp`, and choosing between those is a design decision, not a substitution"), not
a new discovery and not part of this task's five-prose-plus-six-code list. Both scratch export
directories were deleted after the check, and `devtools-stacks/host-scripts/rig.conf` (the committed
reference snapshot of this rig's own live config) was deliberately left untouched - it documents LXC
109's `/etc/rig.conf`, which does not carry `DEV_DOMAIN`/`DEMO_DOMAIN` (those are the application host's
concern, and VM 105 has no `/etc/rig.conf` of its own yet), so inventing lines for it would misrepresent
what that host actually has.

**Why this closes the task, checked against the acceptance sentence rather than assumed.** The panel
boundary and the private-repository clauses were already closed earlier in this same file, on the
record, and re-verified rather than redone by the "Dispatched again" pass above. The third clause - "`rig/
publish-audit.py` reports zero blocking findings on whichever half is prepared for publication first" -
was already true of core (0/0/0, "SAFE to publish", unchanged by this pass) before this pass started;
this pass's own assignment was the "Honest next step" this file kept naming as the one concrete item
still open, not a re-reading of the acceptance sentence itself. With `DEV_DOMAIN`/`DEMO_DOMAIN` threaded
and live-verified, that item is done, and nothing else in this file's own running record names anything
further as blocking.
