---
id: rig-sec-30-a-live-gateway-key-in-a-stale-core-staging-tree
project: free-llm
source: audit
severity: blocker
depends_on: []
evidence:
  - "`/mnt/mega/free-llm-core/devtools-stacks/litellm/llm-verify:5` (mtime 2026-09-07, 957 bytes) contains a
    gateway key in clear text: `KEY = \"<the gateway key, redacted>\"`. `/mnt/mega` is the MEGA-synced tree,
    so this is on the cloud account, with version history."
  - "**The key is still live.** Read-only check from the gateway host, 2026-09-13:
    `pct exec 104 -- curl -s -o /dev/null -w '%{http_code}' -H 'Authorization: Bearer <key prefix, redacted>'
    http://127.0.0.1:4000/v1/models` -> `200`. It has not been rotated."
  - "Found by this repo's own guard, run against that path: `python3 rig/publish-audit.py
    /mnt/mega/free-llm-core --side core` -> `=== secrets: 1` / `openai-style key 1 e.g.
    devtools-stacks/litellm/llm-verify:5 <key prefix, redacted> chars` / `=== verdict: 1 findings block publication`."
  - "It is the only copy left on the mirror: `grep -rl '<the gateway key, redacted>' /mnt/mega/free-llm
    /mnt/mega/free-llm-core /mnt/mega/free-llm-public` returns that one file. The **committed** core repo
    fixed this - its `litellm/llm-verify:18-20` reads the key from the file that owns it and says so:
    `Never a literal: this tool is copied to the mirror. It used to be \\`KEY = \"sk-...\"\\` right here,
    and the mirror carried it to the cloud account in clear`. `/mnt/mega/free-llm-core` is a *stale
    staging copy* of the pre-split layout (it still has a `devtools-stacks/` directory, which the git core
    repo does not) and is not a git repository at all (`git log` there -> `fatal: not a git repository`)."
  - "A second, lower-severity leak in the same family: `/mnt/mega/free-llm-public/devtools-stacks/serverkit-mcp/id_sk:1`
    `an OpenSSH private-key header line` (mtime 2026-08-04, mode 600, 419 bytes). It differs from the live
    key at `/opt/stacks/serverkit-mcp/id_sk` on LXC 109, so it is a superseded key rather than the current
    one, and the current `free-llm` tree correctly excludes it (no such path under `/mnt/mega/free-llm`).
    `free-llm-public` (mtime 2026-09-04) is a stale whole-rig snapshot: `publish-audit.py --side core`
    scores it at `=== verdict: 80 findings block publication` - 47 container ids, 20 mdns names, 5 room
    uuids, 3 `pct` calls, 3 operator mails, 1 hypervisor path."
acceptance: "no clear-text key material remains anywhere under the mirror root - a recursive scan for
  key-shaped strings and private-key headers over the whole synced tree returns nothing - and the stale
  staging trees that carried them are gone from the mirror, verified by `ls` no longer listing them.
  Rotation is explicitly **not** part of this acceptance: the owner decided on 2026-09-13 that the MEGA
  account is personal and the exposure does not warrant stopping every room, the panel and the bridge at
  once, which is what rotating the single shared key would currently cost (see
  `rig-model-13-no-request-can-be-traced-to-a-room` for why one shared key makes rotation all-or-nothing)."
generated_by: audit
---

# A live gateway key in a stale core staging tree

Found while auditing the core/rig split for hardcoded settings, not looked for. It is filed separately
because burying a live credential inside a task about language defaults is how it gets missed.

`keys.md` already says a rotation is owed from the 2026-09-09 finding that five keys had sat in clear text
on the mirror. This is a sixth, in a directory that the earlier sweep did not cover because it looks like
the publishable half and the publishable half was assumed clean. The *committed* core repo genuinely is
clean - `publish-audit.py --side core` over the git tree finds nothing. What is dirty is a leftover
pre-split staging copy of it sitting next to it on the same cloud-synced mount, which nobody publishes and
nobody cleaned up.

Two things follow, and the second matters more than the first:

1. **Rotate the key.** It answers 200 today.
2. **The audit's blind spot is the directory list, not the patterns.** `publish-audit.py` takes a root as
   an argument, so it only ever sees what someone points it at. Both leaks are in trees that exist on the
   mirror but are not either repository - `free-llm-core` (stale staging) and `free-llm-public` (stale
   snapshot). Whatever runs the guard should run it over `/mnt/mega` as a whole, on a timer, rather than
   over the two trees that are expected to be clean.

## Boundaries

Nothing was changed. The key was verified live with a single read-only `GET /v1/models`; no write, no
config edit, no rotation attempted - LXC 104's gateway automation and LXC 109's per-room key work are both
being edited by other agents right now, and revoking a key underneath them would look like their bug.

## Resolution, 2026-09-13

The owner's decision, taken in the same shape as the 2026-09-09 finding: **delete the stale trees from the
mirror, do not rotate** - the MEGA account is personal, and with one shared key (`rig-model-13`) a rotation
stops every room, the panel and the bridge at the same moment.

What was checked before deleting anything, because the premise turned out to be wrong in a useful way:

* **MEGA's cloud does not have these paths at all.** `mega-ls /Domains/free-llm-core/devtools-stacks` and
  `mega-ls /Domains/free-llm-public` both return `Couldn't find`. They existed only on the app host's disk
  (`/opt/data/cloud/mega/Domains/...`, which LXC 109 mounts as `/mnt/mega`). The sync had diverged from the
  cloud - the same class of divergence already recorded twice this session, and the reason the client's
  standing `Sync issues detected` banner is not cosmetic. So there were no cloud versions to purge, and
  `mega-find //bin` for `id_sk`, `llm-verify` and `free-llm-public` returned nothing in the rubbish bin.
* **The local working copy is clean and current.** `Domains/free-llm-core` is the flattened, committed
  layout with no `devtools-stacks/`; `free-llm-public` does not exist locally at all. Both stale trees were
  mirror-only remnants.
* **Nothing live depends on `free-llm-public`.** Only `rig/make-public.sh` (which generated it), two skills
  files listing it as a workspace project, and code-server's own VS Code git logs.
* **One file had no counterpart** and was preserved rather than lost: `README-internal.md` ->
  `docs/README-internal-2026-09-04-archived.md`. The other five candidates already exist in `free-llm`.

Deleted from the mirror: `free-llm-public/` (5.7 MB, held the superseded `serverkit-mcp/id_sk`) and
`free-llm-core/devtools-stacks/` (892 KB, held the live key).

A sweep of the **whole** synced tree then found three more, one of them created by this very audit:

* `.stacks-devtools.retired-2026-08-23/serverkit-mcp/id_sk` - deleted.
* `free-llm/.debris/2026-09-09/id_sk` - deleted.
* **This task file itself**, which quoted the live key verbatim three times. Documenting a leak had created
  a new one, in the synced tree, one step before a commit. Redacted in both copies. The lesson is the one
  this file already argued for and is worth stating plainly: `publish-audit.py` is a commit-time gate, and
  a secret reaches the mirror the moment it is *written*, not the moment it is committed - so the guard
  needs to run over `/mnt/mega` as a whole, on a timer, not only over a staged index.

Final state: a recursive scan for key-shaped strings and private-key headers across the entire synced tree
returns nothing. The only residual match is the phrase naming a private-key header in this file's own prose,
which carries no key material. The key was **not** rotated, deliberately.
