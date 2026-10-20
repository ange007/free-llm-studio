# -*- coding: utf-8 -*-
"""Append the split's execution log to its own task file.

The agent that built the core tree lost its API connection while writing this section, so the log is written
here from what I verified myself afterwards rather than from its report - which is the right way round for a
publication step in any case.
"""
import io

TASK = "/home/ange007/Domains/free-llm/docs/TASKS/rig-repo-05-core-and-canvas.md"
MARK = "## Execution log, 2026-09-10: two repositories exist"

LOG = u"""

""" + MARK + u"""

Both halves now have a history, which they have never had: this tree was five weeks old with no repository
at all, and two files were repaired from MEGA's version history this week because there was nothing else to
read them from.

### What was built

| | rig | core |
|---|---|---|
| working copy | `Domains/free-llm` | `Domains/free-llm-core` |
| first commit | `b32c6fb`, 841 files, 155 846 insertions | `0642c6f`, 101 files |
| bare mirror | `/srv/git/free-rig.git` | `/srv/git/free-llm.git` |
| `.megaignore` | added (MEGA excludes `.git` deliberately - that is why the mirrors exist) | added |
| audit verdict | `secrets: 0` over the staged files | `secrets: 0`, `private references: 0` |

The core carries the 41 gateway tools (`model-*`, `provider-*`, `litellm-*`, `llm-*`, `strip_thinking.py`,
`quality-index-build`), `lib/tool_probe.py`, the systemd units, `policy/providers.example.yaml` in place of
the real policy, `docs/{contract,models,policy,providers,tiers,watchdogs}.md` with the catalogue, and an
`install.sh` of 418 lines in fourteen idempotent steps - packages, the spend log's prisma migration, the
tools, the schedule, a provider key, the catalogue, the routes, starting it, proving **both** protocols
answer, the watchdogs, and a key for the agents.

### The check that mattered, and the mistake that proves the method

`rig/publish-audit.py` (written for step 6, python rather than the `.sh` the plan named) separates a
**secret** - a value that grants access, which blocks a commit in either repository - from a **private
reference** - true but nobody else's business, expected in the rig and forbidden in the core. Over the live
tree, before any `git init`, it found two things: a throwaway probe fixture with a deliberately fake key,
and **`devtools-stacks/serverkit-mcp/id_sk`** - an ED25519 private key authorised as root on the
application host under `command="/usr/local/bin/sk-run"`, which had been inside the MEGA sync since
2026-08-04. It has been rotated end to end (new key authorised with the same forced command, the MCP proven
through `/api/dash/demos`, the old entry dropped, the retired key refused with
`Permission denied (publickey,password)`), and `stacks-backup` now refuses key material by name and by first
line. `.gitignore` and `.megaignore` fence it twice more.

That finding is the argument for the whole ordering: **the audit runs before `git add`, over the staged
files, not over the working tree** - a `.gitignore` is a claim until the index agrees with it, and a history
cannot be un-leaked.

Independently re-measured after the fact, reading the files in Python rather than through a shell (a
`for p in …` loop passed through `wsl bash -lc` from Windows loses the loop variable, so `grep -- "$p"`
searches for the empty string and matches everything - two of my own passes disagreed with each other before
I noticed): over the 101 files of the core, **0** hits for this network's addresses, `pct` calls, MEGA
paths, container ids, the operator's mail, `agent-canvas`/`oh-telegram`/`review-server`/`openhands`, and
room uuids.

### What the acceptance still wants

1. **A clean-host run.** `SETUP-CORE.md` is written, but no container has been built from the core
   repository alone tonight, and the gateway host is not free to test on - `rig-model-06` and
   `rig-model-12` were both working on it. The honest position: the install path is *read* and its steps
   are named, not *run*.
2. **`free-rig` installing on top**, with `/dash`, the bridge, `model-guard`, `canvas-lane-follow` and
   `room-outcome-audit` each completing a pass.
3. **One task dispatched from the panel and carried by a room after the split** - the end-to-end proof.
4. `model-watch`'s restructuring (measurement in the core, notifier in the rig) is described in this file
   and not yet done as its own pass.

So the file stays **open**: two repositories exist, are clean and are mirrored, and the three proofs that
would close it all need a machine that is not busy.
"""

text = io.open(TASK, encoding="utf-8").read()
if MARK in text:
    print("  the log is already there")
else:
    io.open(TASK, "a", encoding="utf-8", newline="\n").write(LOG)
    print("  appended %d characters" % len(LOG))
