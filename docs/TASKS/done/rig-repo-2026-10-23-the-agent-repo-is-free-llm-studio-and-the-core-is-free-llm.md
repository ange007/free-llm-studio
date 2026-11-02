---
id: rig-repo-2026-10-23-the-agent-repo-is-free-llm-studio-and-the-core-is-free-llm
project: free-llm-studio
source: owner
severity: minor
depends_on: []
evidence:
  - "The owner (2026-10-23): the names read backwards. The product is the free-model gateway (core); the server agent (rooms, panel, bridge, host scripts) is an add-on to it. Proposed names: this repo `free-llm-agent`, the core `free-llm`."
  - "The owner (2026-10-25): this repo is `free-llm-studio`, not `free-llm-agent` - it is a workshop (rooms, review, panel, sync, toolchains), not one agent. The core stays `free-llm`."
  - "The remotes already half-agree: the core pushes to /srv/git/free-llm.git and calls itself free-llm inside (87 files), only 4 core files say free-llm-core; this repo pushes to /srv/git/free-rig.git. The mismatch is the two local directories, ~/Domains/free-llm (this repo, also KIT_DIR and the MEGA tree /mnt/mega/free-llm on CT 109) and ~/Domains/free-llm-core."
  - "Blast radius measured 2026-10-23 with git grep in this repo: `/mnt/mega/free-llm` 187 mentions, `Domains/free-llm` 102, `Domains/free-llm-core` 40, `free-llm-core` in 88 files, KIT_DIR in 44 files (read through one owner since audit F11: rigcore.common.config.kit_dir()). `/usr/local/lib/free-llm` (505) and the FREE_LLM_* settings name the installed product and stay as they are."
acceptance: "this repo lives in ~/Domains/free-llm-studio, /mnt/mega/free-llm-studio on CT 109 and /srv/git/free-llm-studio.git; the core lives in ~/Domains/free-llm and its pin tool, docs and contract name it so; KIT_DIR=free-llm-studio on every host; no path literal of the old names is left outside a list of aliases kept for one release (a test greps for them); a full suite, a panel smoke and one room dispatched end to end pass after the move; the operator's memory notes and CLAUDE.md files point at the new paths."
generated_by: owner
proposed_on: 2026-10-23
priority: P3
estimate_h: 8
status: done
outcome: "Phase B done: this repository is free-llm-studio (665380a2 rename: this repository is free-llm-studio, 062863db phase B target); the core takes the name free-llm in the later window. Triage 2026-11-02."
---

# The agent repo is free-llm-studio and the core is free-llm

Two directories trade a name, so the order matters: a reader that still says `free-llm` must never resolve to the
wrong repository halfway through. Do it in two releases, with the rig quiesced (autodispatch off, no live room) for the
directory moves:

1. **This repo -> free-llm-studio.** Make every path come from KIT_DIR / `config.kit_dir()` (F11 did most of rigcore;
   grep host scripts, units, canvas hooks, rig/, docs). Rename the mirror (`free-rig.git` -> `free-llm-studio.git`, keep
   the old name as a symlink for one release), the MEGA folder (one move, not a copy: MEGA spreads truncation), the
   CT 109 mount path and KIT_DIR in every rig.conf. The old `free-llm` directory is then gone.
2. **free-llm-core -> free-llm.** Move ~/Domains/free-llm-core to ~/Domains/free-llm, update `rig/core-pin`'s default
   (`CORE_PIN_REPO`), docs/contract.md and the 40 `Domains/free-llm-core` mentions; the core's own 4 mentions.
3. Memory notes, CLAUDE.md files and the VS Code workspace follow; aliases dropped after one clean release.

## Step 2 done 2026-10-26 (code side)

The core checkout's default name is `~/Domains/free-llm` in `rig/core-pin`, `rig/rig-ship` (`core_repo_facts`) and `rig/releasecut.py`
(`default_core_checkout`); the `units.json` key and every live mention of the core repo by name follow. Alias rule, marked `alias until
the next release`: when `~/Domains/free-llm` does not exist and `~/Domains/free-llm-core` does, the old one is used (`$CORE_PIN_REPO`
always wins). The operator moves the directory after the commit ships; the next release drops the alias lines.
`tests/test_core_checkout_is_free_llm_2026_10_26.py` pins the rule and that no other live line names the old path. Left on purpose: task ids
and `project: free-llm-core` of existing task files, `/mnt/mega/free-llm-core`, the project-selection skill trigger lists, history.

**Operator, 2026-10-26:** the core checkout moved by hand to WSL ~/Domains/free-llm (git worktree list clean). The stale partial copy /opt/data/projects/free-llm-core on VM 105 (no MEGA pair, 808K, HEAD 4615719) was archived to VM 105 /var/backups/stale-copies/free-llm-core-mega-copy-20261026.tgz and removed (owner approved); its sync unit and room project-list entry went with it.
