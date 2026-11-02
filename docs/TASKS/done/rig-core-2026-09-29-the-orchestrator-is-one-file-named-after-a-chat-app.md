---
id: rig-core-2026-09-29-the-orchestrator-is-one-file-named-after-a-chat-app
project: free-llm-studio
source: owner
severity: important
evidence:
  - "Owner, 2026-09-29: 'why is the bridge tied to Telegram (the subdirectory)? Shouldn't it be split?'"
  - "devtools-stacks/oh-telegram/bridge.py at origin/main: 22,836 lines, 666 top-level functions, 1.2 MB,
    49 commits in 14 days. About 180 lines mention Telegram. The rest is the rig's orchestrator: gate
    (tests, validate, lint, autofix, hygiene), review (static reviewer, agent reviewer, arbiter,
    escalation), merge and auto-merge, lane handover, cards, notices, goal records."
  - "It is a single-file bind mount (/opt/stacks/oh-telegram/bridge.py), so any change restarts the whole
    orchestrator, container oh-telegram."
  - "2026-09-28/29: five agents patched bridge.py concurrently (lint gate, notices, merge path, escalation,
    panel summaries). Each had to re-check md5 parity and rebuild on the others' live changes, and work was
    serialised behind it. That was the main reason the day's fixes were slow."
  - "Code is duplicated across monoliths: render_outcome_section() exists in bridge.py and in
    host-scripts/review-server (15,339 lines)."
acceptance: "bridge.py becomes a thin entry point over a package (e.g. devtools-stacks/rig-core/) of domain modules:
  canvas, records, gate, review, merge (incl. automerge), lanes, cards/notices, telegram (an optional
  adapter). Code shared with review-server lives in one module that both import. The container mounts the
  package directory, not a file, and is renamed (rig-core, keeping the old name as an alias during the
  move). Each module is moved in its own behaviour-preserving commit, with the full tier 1-3 suite green on
  Linux and md5 parity per module, starting with gate and merge; proven by one day of rooms reaching review
  and merge with no regression, and by two agents changing different modules the same day without a
  parity conflict."
generated_by: owner
proposed_on: 2026-09-29
priority: P2
estimate_h: 1
triage: "umbrella, shrinking: bridge.py 22836 -> 10469 lines; telegram handle/handle_callback and events_loop remain; close with step 20 (merged into step 19) (2026-10-13)"
status: done
outcome: "devtools-stacks/studio-bridge/bridge.py is a 186-line entry point over the rigcore package (devtools-stacks/rig-core/rigcore); landed in 966cec7e (rigcore: the bridge, rooms, reviews and merges). Triage 2026-11-02."
---

# The orchestrator is one file named after a chat app

Do this after the in-flight room-behaviour work (escalation, split planner, auto-merge rule, write hook)
has landed. Do not do it in the same change as new features: a move is a move. Update rig-architecture
and rig-change skills, SETUP-NEW-RIG.md and the tests' loaders (tests/conftest.py) in the same series.

## Merged from rig-bridge-2026-09-29-two-git-wrapper-families-duplicate-git-safety-logic.md (2026-10-13)

Source closed to `docs/TASKS/rejected/rig-bridge-2026-09-29-two-git-wrapper-families-duplicate-git-safety-logic.md` (full text preserved there).

Condition on the umbrella's design: review-server `git_in` / `git_ok_in` / `git_ok` (lines 77-110) are still a separate wrapper family from rigcore's; when the orchestrator is split, there must be one git-safety layer.

### Acceptance carried from the source

> This task is not itself the fix (see 'what changes' below); it is accepted once the filed bridge.py split task (rig-core-2026-09-29-the-orchestrator-is-one-file-named-after-a-chat-app) explicitly names review-server's git_in/git_ok/git_ok_in family as a consumer of whatever git-safety module the split produces, i.e. the design doc or first commit of that split lists review-server as a second caller, not just bridge.py's own internals.

### Source text

> # Two git-wrapper families duplicate git-safety logic
>
> ## Why
> `bridge.py` and `review-server` each independently reimplement "run git safely in a project directory."
> Today the two do different things (bridge.py's family does full lifecycle: commit, branch, merge, with
> the CR-only-dirt safety rule baked in; review-server's family is read-only: status, diff, log for
> display), so this is not yet a bug. But it means the one safety-critical rule the architecture skill
> calls out by name — merges refuse on a dirty tree unless the dirt is CR-only — lives in exactly one of
> the two families, and the moment review-server needs a write path (or bridge.py needs a read-only
> display helper review-server already has), the choice will be either duplicate the logic a third time or
> reach across module boundaries that were not designed for it.
>
> ## What changes
> Nothing is changed by this task directly — it is a design note, not a code change, because the right fix
> depends entirely on how `bridge.py` gets split (already filed and higher-priority). What changes is that
> the split's design explicitly considers review-server's `git_in`/`git_ok_in`/`git_ok` as a second
> consumer of whatever git-safety module comes out of the split, so the two families converge on one shared
> module instead of the split producing a bridge.py-only package that review-server still can't use.
>
> ## Out of scope
> - Doing the bridge.py split itself — tracked by `rig-core-2026-09-29-the-orchestrator-is-one-file-named-after-a-chat-app`.
> - Any change to review-server's own structure — tracked by `rig-panel-2026-09-29-the-panel-server-carries-its-whole-front-end-as-python-strings`.
> - Changing the CR-only-dirt merge rule itself.
>
> ## Depends on
> `rig-core-2026-09-29-the-orchestrator-is-one-file-named-after-a-chat-app` (bridge.py split — this task's
> acceptance criterion is a condition on that task's design, not independent work).
