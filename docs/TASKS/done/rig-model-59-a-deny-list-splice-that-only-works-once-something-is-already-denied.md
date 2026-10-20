---
id: rig-model-59-a-deny-list-splice-that-only-works-once-something-is-already-denied
project: free-llm
source: measurement
severity: major
evidence:
  - "Found while porting model-watch's prune_dead guard to free-llm-core: `model-guard`, `model-refusals`
    and `model-daily-cap` (both repos - confirmed the same literal in this rig's own
    devtools-stacks/litellm/ copies, not just core's) add a deny entry by string-splicing on the literal
    text `\\ndeny:\\n` (block-style YAML). `.replace()`/`.find()` against that exact literal silently does
    nothing when the policy's `deny:` key is flow-style (`deny: {}`) instead - no error, no log, the
    write simply does not happen. `litellm-unpin` hits the same anchor but at least prints \"the policy
    has no deny section — leaving it alone\" when it can't find it, rather than failing silently."
  - "Live right now, this rig's own /etc/litellm/providers.yaml already has real entries under deny: in
    block style, so the three silent tools are not currently broken - the bug is latent, not active. It
    would bite the moment deny: is ever emptied back to flow style (a fresh install starts exactly there:
    free-llm-core's own policy/providers.example.yaml ships deny: {}), and nothing would visibly announce
    that the very first attempted deny after that point had failed. model-plan, policy-drift,
    model-widen and chain-audit were checked and read deny safely (not string-splicing), so this is not a
    rig-wide pattern - just these three (four, counting litellm-unpin's milder version) tools."
acceptance: "each of the three silent tools either detects flow-style deny: and converts it, or refuses
  loudly (the way litellm-unpin already does) instead of writing nothing - proven by running each against
  a policy file that starts as deny: {} and confirming the entry actually lands, or a visible refusal
  appears instead of a silent no-op."
generated_by: measurement
---

# Three tools assume a shape their own example file doesn't have

`model-guard`, `model-refusals` and `model-daily-cap` add a deny entry by finding the literal substring
`\ndeny:\n` and splicing text after it - which only exists when the YAML key is already in block style.
`free-llm-core`'s own shipped `policy/providers.example.yaml` has `deny: {}` (flow style), so a fresh
install following its own example would have all three tools silently fail to record a deny the first
time one is needed, with nothing in the log to say so. This rig's live policy already has block-style
`deny:` entries, so it isn't hit today - but the same latent gap sits in this rig's own copies of the
same three tools, not just core's, and any future full reset of the deny list (a real, if rare,
operation) would reproduce it here too.

## What to check before fixing

Read all four tools' deny-write path (`model-guard`, `model-refusals`, `model-daily-cap`,
`litellm-unpin`) and decide on one consistent behaviour: either normalise flow-style `deny: {}` to block
style before splicing (so any of these tools can turn a fresh install's example policy into one it can
actually write to), or fail loudly and identically across all four rather than three of them staying
silent and one printing a message. Whichever shape is chosen, verify it against a real `deny: {}` starting
file, not just the block-style one this rig's live policy already has.

## Closed

Read all four deny-write paths first. Re-checked against the evidence: `model-guard`'s `deny()` is
silent (reports `denied ...` / returns `True` while writing nothing back), `model-daily-cap`'s
`add_block()` is silent (returns the policy text unchanged, no message), `model-refusals`'s `add_deny()`
already had a loud `"the policy has no deny block"` refusal for this exact case, and `litellm-unpin`'s
`deny_in_policy()` already had its own loud refusal. So two were truly silent, one already refused
loudly, and one printed a milder loud message - three different behaviours, none of them able to
actually record a deny once the file starts flow-style.

Chose (a): added an identical `ensure_block_deny()` helper to all four tools that turns `deny: {}` /
`deny: null` / `deny: ~` into a bare block-style `deny:` before the existing splice runs - the same
idiom `model-daily-cap`'s own `provider_budgets()` already uses for `paused:`, and the same empty
mapping every safe reader in this rig treats identically (`model-plan`, `policy-drift`, `model-widen`,
`chain-audit` all read `.get("deny") or {}`, confirmed by grep). This is a same-format, text-level
rewrite (flow-empty to block-empty), not a real YAML restructuring, so it fits the raw-text-splice
style the whole policy-write pipeline already uses - a full YAML round-trip was rejected because it
would throw away every entry's inline comments per `litellm-unpin`'s own docstring
("not through `yaml.safe_dump`... the comments are what outlives us"). Each of the four still falls
back to the same loud refusal message as before if `deny:` is not found at all even after
normalising (a policy missing the key entirely - a different, worse problem this fix does not
pretend to solve).

Verification: built a harness that imports each (patched) tool as a module, monkey-patches its
`POLICY` constant to a throwaway copy of the live policy with the `deny:` block replaced by
`deny: {}`, and calls the real deny-writing function directly (`deny()`, `add_deny()`, `add_block()`,
`deny_in_policy()`) - never touching `/etc/litellm/providers.yaml`. Ran it on LXC 104 (`192.168.1.162`)
both before and after the fix:

- before: `model-guard` printed `denied totally-fake-test-model ...` and returned `True`, but
  `deny` stayed `{}` in the file - the exact false-success bug. `model-daily-cap`'s `add_block()`
  returned the text unchanged. `model-refusals` and `litellm-unpin` both refused with a message and
  wrote nothing (their pre-existing loud path).
- after: all four landed the entry - `deny` in the fixture held the new key in every case, and
  `model-guard`/`model-refusals`/`litellm-unpin` returned `True` (`model-daily-cap`'s `add_block()`
  returns text, not a bool; its returned text differed from the input, i.e. changed).

Deployed live: a patch script at
`rig/.a-deny-list-splice-that-only-works-once-something-is-already-denied.py` applies the identical
change to `/usr/local/bin/{model-guard,model-refusals,model-daily-cap,litellm-unpin}` on LXC 104,
idempotently (skips if `ensure_block_deny` is already present), `ast.parse`s the result before
writing, and backs up each live file first with `shutil.copy2` (mode preserved) as
`<tool>.bak-<slug>`. Dry-ran the patch locally against the pre-fix originals (extracted from this
commit's parent) and diffed the result byte-for-byte against the hand-edited, harness-tested copies
in this repo - identical. Installed it live on LXC 104: all four backups now exist at mode 755
(matching the originals), `/etc/litellm/providers.yaml`'s checksum is unchanged
(`0464c1ab78878b90459f7d263a0f7952`, before and after), and `model-daily-cap --dry-run` /
`model-refusals --dry-run` both ran cleanly against the real live policy afterward (`model-guard`'s
and `litellm-unpin`'s full runs were not exercised live, since their main loops make real provider
probes unrelated to this fix; both were `py_compile`d and `model-guard --help` was run to confirm no
import/syntax break). The fix is inert on the live policy today (it already has block-style `deny:`
entries) and only changes behaviour the next time the deny list is emptied back to `{}`.
