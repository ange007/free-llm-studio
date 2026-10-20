---
id: rig-model-37-a-policy-comment-is-not-a-durable-record
project: free-llm
source: measurement
severity: minor
evidence:
  - "`provider-apply` writes `/etc/litellm/providers.yaml` with `yaml.safe_dump(data, allow_unicode=True, sort_keys=False, width=100)` in two places - the `forget a basket` path and the `record provenance for a provider` path, the latter being an ordinary panel action - and a YAML round-trip keeps no comments"
  - "measured 2026-09-13: `grep -n 'rig-model-03' /etc/litellm/providers.yaml` returned nothing before rig-model-03 was worked on, although `rig/.floors-back-60.py` had written a three-line note ending `see rig-model-03` above each of four floors, and `rig/.floor-60.py` had written a four-line note above three of them. Neither survives anywhere in the live file"
  - "the same round-trip is why the `tiers:` block carries no comments at all today while hand-written ones elsewhere in the file (`llm7: 1200   # via the panel 2026-09-09`, the `local_floor` paragraph) survive - those were written after the last `provider-apply` write, not because they are protected"
  - "three tasks now rest on the convention: `rig-model-02`, `rig-model-03` and `.floors-back-60.py` all say the decision is recorded 'in the policy comment'. rig-model-03's own acceptance names it as one of the two ways to close"
acceptance: "either `provider-apply` stops round-tripping the whole policy through `safe_dump` for these two edits - editing the lines it means to change, the way `model-guard`'s `set_floor()` already does - or the decisions that currently live in policy comments are moved somewhere a YAML dump cannot erase, and the convention stops being recommended in task acceptances"
outcome: "the round-trip went, not the convention. `provider-apply`'s two `safe_dump` writes are line edits now, all six of its policy writes go through one `policy_write()` door that refuses any text holding fewer comments than the file already does, and `litellm-snapshot` says so within ten minutes if any other writer erases them. Measured on LXC 104: before, `record_provenance()` took the policy from 65 comment lines to 0; after, a real `provider-apply` run of the `set_base` panel action left all 71 standing, rig-model-03's own floor note among them"
generated_by: measurement
---

# A decision written into the policy comment does not survive the next `provider-apply`

`model-guard` is careful about this: `set_floor()` rewrites the single `min_quality` line it means to
change and steps over everything else, so comments around it live. `provider-apply` is not - twice it
loads the policy, edits a key, and writes `yaml.safe_dump(data)` back over the whole file. PyYAML does
not carry comments through a load/dump cycle, so every comment in `providers.yaml` is dropped, including
ones nothing in that edit was about.

This is not theoretical. Both 2026-09-07 floor scripts wrote their reasoning into the policy next to the
number they changed, exactly as the convention asks. By 2026-09-13 neither note existed. The dangling
`see rig-model-03` reference that task was filed to resolve had not gone stale - it had been erased, and
the task was written from the scripts in `rig/`, which is the only place the reasoning survived.

The cost is quiet: the next person to look at `min_quality: 60` sees a bare number, and the measurement
that chose it is somewhere in a patch script they have no reason to open. rig-model-03 has now written a
fuller note into that same spot, which will go the same way the first two did.

Either the round-trip goes, or the convention does. Recommending "write it into the policy comment" in a
task's acceptance while a routine panel action erases it is the part that should not stand.

---

## What was done, 2026-09-13

### The fork, and which side it went

The acceptance offered two: stop the round-trip, or move the reasoning out of the policy to somewhere a
dump cannot reach. It went the first way, and the reason is discoverability. A comment sits beside the
number it explains; the next person to read `min_quality: 60` reads the measurement that chose it without
knowing there is a second file to open. Split into a sibling, the fact survives and stops being found -
which is most of the way back to the failure this task describes, where the reasoning survived in
`rig/.floors-back-60.py` and nobody had a reason to look there.

That only holds if the comment actually survives, so the round-trip had to go. It was not a large change:
four of `provider-apply`'s six policy writes already edited lines rather than dumping, as do
`model-guard`'s `set_floor()`, `model-daily-cap` and `litellm-unpin` - whose own docstring says "as text,
not through `yaml.safe_dump`: every line in that file carries a comment with its reason". Two writes were
the odd ones out. `ruamel.yaml` would have preserved comments through a dump, but it is not installed on
104, and it would become a dependency everywhere `yaml.safe_dump` is used to buy what six line edits give.

### The mechanism, which is the part that had to outlive tonight

Converting two functions fixes two functions. The acceptance is about the mechanism, so it is in two
layers, and the second needs no cooperation from anyone:

**`/usr/local/bin/provider-apply`** - `policy_write()` is now the only door out of this file. It parses
before writing, **refuses any text holding fewer comments than the file already does**, keeps a
`.bak-<slug>`, and replaces via fsync + `os.replace` with the mode carried over. All six writes go through
it, so a future edit here cannot quietly erase the record either. A caller genuinely removing a commented
line declares how many, in numbers. Two side effects worth naming: `register()` had no parse check at all
and now has one - it was the single writer in the file that could leave the policy unreadable for every
other tool - and every policy write is now atomic rather than truncate-in-place.

**`/usr/local/bin/litellm-snapshot`** - the layer that covers writers this task never touched.
`model-setup`'s wizard still rebuilds the policy from scratch through `safe_dump`; so could the next
script anyone writes. The snapshot pass already runs every ten minutes, already sees every change to the
policy whoever made it, already escalates through `rig-notify`, and `/etc/litellm` is a git repo, so the
copy from before is one `git show` away. It now notifies when a snapshot finds the policy has lost more
than three quarters of its comments - the shape of a round-trip, which takes all of them, and not the
shape of ordinary editing: `litellm-unpin` removing a pin takes its four-line note along, a few percent.

Patch: `rig/.a-policy-comment-is-not-a-durable-record.py`, idempotent, `ast.parse` before install,
`.bak-policy-comment-is-not-a-durable-record` beside both files.

### The repro, on the real tool, before the fix

`rig/.a-policy-comment-is-not-a-durable-record-repro.py` loads the real `/usr/local/bin/provider-apply`, points its `POLICY` at a copy of
the live policy, writes a comment of exactly the shape the convention asks for, and calls the two writes:

```
comments before: 65 (probe present: True)
record_provenance() -> 'recorded who/when/why in the policy'
comments after record_provenance: 0 (probe present: False)
comments after policy_forget: 0 (probe present: False)
VERDICT: comments ERASED
```

One ordinary panel action, 65 comments to 0. The same script against the patched tool:

```
comments before: 65 (probe present: True)
comments after record_provenance: 65 (probe present: True)
comments after policy_forget: 65 (probe present: True)
VERDICT: comments SURVIVE both writes
```

Also checked on the copy: provenance for a basket that already has one is replaced in place rather than
written twice; every other key in the policy is unchanged after a provenance write; `policy_forget`'s
`paid` path removes one key and no more; the door refuses `yaml.safe_dump(doc)` with *"this write would
erase 65 comment(s) - refused (rig-model-37)"* and the refused text does not land; a legitimate write that
adds a comment goes through, keeps mode `0640`, leaves a `.bak-` and no temp file.

### The proof against production

Not a copy. `/etc/litellm/providers.yaml` itself, with a real request through the inbox and a real
`provider-apply` run - the `set_base` panel action, whose `record_provenance()` is the erasure in this
task:

```
=== before ===
comment lines: 65
rig-model-03 floor note lines: 6
wrote the note above `provenance:`
comment lines after writing the note: 71

=== the real automation: a set_base request for ollama, through provider-apply ===
rig-model-37-proof.json  ok: set OLLAMA_BASE_URL to http://127.0.0.1:11434;
                             recorded who/when/why in the policy;
                             the endpoint answered: HTTP 200 at /api/tags; enabled `ollama`

=== after ===
comment lines: 71
rig-model-03 floor note lines: 6
rig-model-37 note lines: 1
provenance:
  ollama:
    when: '2026-09-13 18:26'
    by: provider-apply
    why: "endpoint set from the panel: http://127.0.0.1:11434"
the policy still parses
```

The subject is not a synthetic probe. `rig-model-03` closed with *"the reason is now written into the
policy comment beside all three floors"*, and this task predicted that note would go the way the two
2026-09-07 notes went. It is still there, across the write that would have taken it.

Comparing the parsed policy across that run, the only value that changed is `provenance.ollama.when`. The
watch block was tested against a throwaway git repo holding the real policy: silent when nothing changed,
silent when ordinary editing removed one comment, and on a `yaml.safe_dump` round-trip -

```
NOTIFY: providers.yaml lost 65 of its 65 comments on openwebui (now 0). A policy comment is the durable
record of why a number is what it is, and whatever just wrote the file erased them - see rig-model-37.
The copy from before: cd /etc/litellm && git show HEAD:providers.yaml
```

### The convention stays, and is now true

The acceptance's second branch ended "and the convention stops being recommended in task acceptances".
That clause belonged to moving the reasoning elsewhere. Since the round-trip went instead, `rig-model-02`,
`rig-model-03` and `.floors-back-60.py` need no amendment - what they say is recorded in the policy
comment now actually is.

### Routing

Untouched, and confirmed. `llm-verify`: 12 of 13 lanes answer. `review` returns 429 from an upstream
opencode 5-hour usage limit ("Resets in 1hr 52min") and `smart-reserve` times out through its
mistral/agent fallback - both provider-side capacity, neither related to policy comments.

Worth recording for whoever reads the timing: three proxy restarts landed during verification, all from
concurrent automation - `model-repair` at 18:26:58 finding `plan` rate-limited and re-planning, then
`litellm-reload --why model-plan` at 18:31 and again at 18:35. `provider-apply` calls `litellm-reload`
only on the `remove` path, which was not run. The `deny.gemini-3.5-flash` and `pin_head.plan` entries that
appeared in the policy over the same window are `model-daily-cap`'s and `model-repair`'s, not this
change's.

### Still open, and deliberately not done here

`model-setup` rebuilds the policy from seven keys through `safe_dump` - it drops `deny`, `tiers`
overrides, `paused`, `pin_head` and the rest wholesale, comments being the least of it. That is a real
landmine and a different finding; the snapshot watch is what covers it tonight.
