---
id: rig-canvas-2026-09-23-two-guards-the-dispatcher-runs-exist-only-on-the-live-host
project: free-llm
source: measurement
severity: minor
evidence:
  - "hooks-dispatch.py ORDER names deny-shared-checkout-writes, deny-git-writes, deny-db-reset,
    dedupe-reads, big-read-guard, skill-on-tool. LXC 109 /root/.openhands-canvas/hooks/ has all six;
    devtools-stacks/canvas-workspace/ has no deny-db-reset.py and no skill-on-tool.py (2026-09-23)."
  - "The dispatcher is fail-open per guard (`dispatch: %s не завантажився` on stderr, call proceeds), so a
    rig provisioned from the repo runs without the database-reset guard and nobody is told."
  - "Until 2026-09-23 oh-provision installed only deny-git-writes.py into the hooks directory and sent
    hooks-dispatch.py itself to /root/canvas-workspace, where hooks.json does not look; fixed in the same
    commit as git-guard.py for the files the repo has."
acceptance: "deny-db-reset.py and skill-on-tool.py are in devtools-stacks/canvas-workspace with md5 equal
  to the live copies, oh-provision installs them, and a fresh-rig dry run lists all six guards in the
  hooks directory."
generated_by: measurement
proposed_on: 2026-09-23
done_on: 2026-09-23
---

# Two guards the dispatcher runs exist only on the live host

Pull them into the repo from LXC 109 (they are the reference), then let oh-provision install them.

## Result (2026-09-23)

- Copied byte for byte from LXC 109 `/root/.openhands-canvas/hooks/`: `deny-db-reset.py`
  `47484d861400f216eb374de65fbd415a`, `skill-on-tool.py` `5b819bc27b5477789856e93d85cad5d2` - repo equal
  to live. Neither reads anything outside the hooks' own paths; no key material.
- `oh-provision` installs both into the hooks directory at 0755 beside the other four
  (`rig/.two-guards-exist-only-on-the-live-host.py`); `/usr/local/bin/oh-provision` on LXC 109 equals the
  repository copy.
- Dry run on LXC 109 against a mirror holding only this `canvas-workspace/`: step 4 installs
  `deny-shared-checkout-writes`, `deny-git-writes`, `deny-db-reset`, `dedupe-reads`, `big-read-guard`,
  `skill-on-tool` (the six of `hooks-dispatch.py`'s ORDER), plus `hooks-dispatch.py` and `git-guard.py`,
  all `install -D -m 0755 ... /root/.openhands-canvas/hooks/`.
- Wiring: every one of the six has a `main()`, the dispatcher's HOOK_DIR is where they are installed, and
  a `php artisan migrate:fresh` payload through the live dispatcher in agent-canvas is refused (exit 2,
  deny-db-reset's reason). Hook semantics unchanged; sub-agent hook wiring is a separate task.
