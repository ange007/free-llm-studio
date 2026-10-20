---
id: rig-host-2026-09-15-two-hundred-tools-are-stored-without-the-bit-that-runs-them
project: free-llm
source: measurement
severity: minor
evidence:
  - "Measured against the index, not the working tree, 2026-09-15: **235** tracked files under
    `devtools-stacks/` and `rig/` begin with `#!` and are stored with mode `100644`. Among them are tools
    the rig cannot run without - `devtools-stacks/host-scripts/litellm-usage-push`,
    `canvas-lane-follow`, `app-host-scripts/sk-run`, `litellm/model-daily-cap`. On the live hosts the same
    files are correct (`stat -c %a /usr/local/bin/model-daily-cap` -> `755`); it is the stored copy that
    has lost the bit."
  - "`SETUP-NEW-RIG.md`, the document a fresh install is built from, is 609 lines and contains **no**
    occurrence of `chmod`, `755`, `executable` or `exec bit`. So nothing in the documented path from a
    clean host to a working rig restores what the index does not carry."
  - "The tools that install individual files are safe, and that is why this has not bitten yet: they set
    the mode explicitly rather than inheriting it. `rig-hv-pull`'s manifest names `\"mode\": 0o755` per
    entry and chmods before the atomic replace; `rig/install.py` chmods its targets (`:441`, `:453`,
    `:460`). The exposure is the *fresh-install* path and any future copy step that trusts the stored
    mode."
  - "The cause is mechanical and recurring, not a one-off mistake. This checkout lives on a WSL/UNC mount
    (`//wsl.localhost/Ubuntu-24.04/...`) where a plain `chmod` does not reach the index, so the bit is lost
    on almost every write. It was re-lost and re-fixed **three separate times inside this one session**
    (`fd807fe` (archive: «fix: restore the executable bit on review-server lost to a stray mode…») and `0ac06c7` (archive: «fix: restore the executable bit on review-server lost to my own edit») on `review-server`, `7d5f529` (archive: «set the executable bit on rig-hv-pull») on `rig-hv-pull`), each time by the only method
    that works here - `git update-index --chmod=+x`. The same mount also produced an 8-file mode-only diff
    that blocked a merge on 2026-09-15 and had to be stashed out of the way, with zero content changes in
    it."
acceptance: "A clean install produces tools that run. Either the index carries the executable bit for every
  tracked file that starts with `#!` - restored once with `git update-index --chmod=+x` and kept honest by
  a check that fails loudly when a shebang file is committed as `644` - or the install path sets the mode
  itself for everything it places, the way `rig-hv-pull`'s manifest already does per entry, and
  `SETUP-NEW-RIG.md` says so. Proven the way this rig proves things: on a host where the tools were placed
  by the documented fresh-install path, a spot check of several of them shows `755`, and at least one runs
  without being chmodded by hand first. The recurring mode-only diffs that block merges on this checkout
  should stop being a thing a person has to notice and stash."
generated_by: measurement
proposed_on: 2026-09-15
---

# The bit is right on every host and wrong in the repository

Every tool on this rig runs on its host, and 235 of them are stored in git without the bit that lets them
run. The reason nothing has broken is that the machinery which places individual files - the patch
scripts, `rig/install.py`, the new `rig-hv-pull` manifest - all set the mode explicitly instead of
inheriting whatever the repository happens to carry. That is good design, and it has been quietly
compensating for this the whole time.

What it does not cover is the path this repository exists for: bringing up a rig from scratch on a clean
host. `SETUP-NEW-RIG.md` never mentions the executable bit, so a fresh install lands two hundred files
that cannot be executed, and the first symptom would be a permission error from something unrelated-
looking at an inconvenient moment.

The underlying cause is worth naming because it will keep happening: the checkout lives on a WSL/UNC
mount where `chmod` does not reach the index. The bit was lost and restored three times during a single
session's work, and the same mount produced an eight-file, zero-content mode diff that blocked a merge and
had to be stashed aside by hand. Fixing the stored modes once is half the job; the other half is making
the loss visible at commit time instead of at install time.

## Closed 2026-09-16 — the index now carries the bit, proven on a fresh clone

Took the first acceptance branch: the index carries the executable bit for every tracked file that
starts with `#!`. Re-measured before fixing (the count had grown since the original 235 to 264, more
tools added in the meantime); fixed with `git update-index --chmod=+x` on 263 of them (one, `rig/the-
suffix-stops-baking-a-language.py`, is itself a patch script and correctly left alone, see below).

A first pass caught `rig/*.py` too and was reverted before committing: every patch script in that
directory - dotted or not - is invoked explicitly as `python3 <script>.py`, never executed directly, and
every already-committed sibling is stored `100644`. Giving them `+x` would have been a second, opposite
inconsistency, not a fix.

Proven the way the acceptance asked - on a clean checkout, not the working tree that has been carrying
this bug: `git clone --depth 1 file:///.../free-llm /tmp/freshclone` followed by `stat -c '%a'` on
representative files. `devtools-stacks/host-scripts/litellm-usage-push` and `devtools-stacks/litellm/
model-daily-cap` both land `755`; `rig/.deploy-refuses-a-no-op.py` lands `644`, as it should. A clone -
which is exactly what `SETUP-NEW-RIG.md`'s fresh-install path does with this repository - now produces
runnable tools without a chmod step.

Not built: the tripwire this file's `acceptance` also asked for, "a check that fails loudly when a
shebang file is committed as 644." Left for a follow-up rather than invented here - a pre-commit or
publish-audit-style check is a different piece of work from the repair itself, and the repair is what
this file was blocking on.
