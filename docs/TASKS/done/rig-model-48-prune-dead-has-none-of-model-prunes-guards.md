---
id: rig-model-48-prune-dead-has-none-of-model-prunes-guards
project: free-llm
source: measurement
severity: minor
evidence:
  - "Found while reconciling `model-watch` (`rig-repo-05`, closed 2026-09-13 for this half): `prune_dead()`
    has none of `model-prune`'s three protections - a local floor, a last-deployment guard, and a keep-list
    exemption. Recorded rather than fixed, since `chains touched: 0 of 47` against today's config - the risk
    is real but not yet live."
  - "104's own measured state names `code-local`/`fast-local` as failing - those two names **are** the local
    floor `model-prune` protects. Nothing currently stops `prune_dead` from removing them from a chain if one
    of those two ever appears in a live chain rather than sitting outside all 47 measured today."
acceptance: "prune_dead cannot remove a chain's last deployment, cannot remove anything on the keep-list, and
  treats a local-floor deployment the same way model-prune does - proven by constructing a synthetic chain
  where the only candidate for removal is a local-floor/last/kept deployment and confirming prune_dead refuses
  rather than removes it, plus a real run against production confirming no currently-live chain is affected
  by the fix (matching the 0-of-47 baseline this task was filed against)."
generated_by: measurement
---

# `prune_dead` can remove a local floor, a last deployment, or a kept model - it just hasn't yet

## Closed 2026-09-13

The three checks were **not copied**. They moved into a new shared module,
`/usr/local/lib/free-llm/prune_guard.py`, and *both* removers now call it - `prune_dead` inside the merged
`model-watch`, and `model-prune` itself, which previously owned the only copy. The task asked for sharing
rather than duplication precisely because `model-watch` had just been found drifted into two copies; this
puts the judgment on the same shelf as `tool_probe.py`, which exists on this rig for the same reason.

Patch: `rig/.prune-dead-has-none-of-model-prunes-guards.py` (idempotent - the second run reports
`0 file(s) changed`). Proof: `rig/.prune-dead-has-none-of-model-prunes-guards-proof.py`.

---

## What was wrong

`prune_dead` was written to remove what a *probe* found dead, and inherited none of the protections the
*removal* side of this rig already had. Against a fixture it removed all three of the things `model-prune`
refuses to touch.

The finding understated the exposure in one way. The task names `code-local` and `fast-local` as the local
floor, and both sit outside every chain today. But `local_aliases()` resolves the floor from
`litellm_params.model`, not from the name, and on the live config it is **six** aliases, four of which
*are* in chains right now:

```
local floor is: agent, bulk-fb5, code-local, fast-fb4, fast-local, plan-paid-fb2
  in chains today: agent, bulk-fb5, fast-fb4, plan-paid-fb2
```

So the dormant case was one twice-failing `agent` away from being live, not one config change away.

Ten chains are also a single link long (`bulk-fb4: ['bulk-fb5']`, `plan-fb4: ['plan-fb5']`, ...). The old
code would have written `alias: []` for any of those - an empty chain, which `model-prune` explicitly
refuses to leave behind (`drop()` discards a chain that loses its last link rather than emptying it).

## The fixtures

Four synthetic configs, each with exactly one twice-failing candidate. Every one is run through both the
patched `model-watch` and the pre-patch copy kept beside it as
`.bak-prune-dead-has-none-of-model-prunes-guards`, so the "old" column is what this rig would have done
tonight. The proxy reload is stubbed and asserted never to have fired.

```
  -- the last link of a chain: removing it leaves `solo: []`
     before      ['solo-fb1']
     old tool    []                           removed=[('solo', 'solo-fb1')]
     new tool    ['solo-fb1']                 removed=[]

  -- an alias on the keep-list
     before      ['kept-fb1', 'lane-fb2']
     old tool    ['lane-fb2']                 removed=[('lane', 'kept-fb1')]
     new tool    ['kept-fb1', 'lane-fb2']     removed=[]

  -- the local floor
     before      ['code-local', 'code-fb2']
     old tool    ['code-fb2']                 removed=[('code', 'code-local')]
     new tool    ['code-local', 'code-fb2']   removed=[]

  -- an ordinary dead link (the control)
     before      ['dead-fb1', 'lane-fb2']
     old tool    ['lane-fb2']                 removed=[('lane', 'dead-fb1')]
     new tool    ['lane-fb2']                 removed=[('lane', 'dead-fb1')]
```

The control is the point of the fourth: a guard that refuses everything has not fixed anything. An ordinary
dead link with a survivor beside it is still removed, still reported, and still reloads the proxy.

Each refusal says why, on stdout, in the tool's own voice:

```
  code-local has failed twice, but it is the local floor - left in every chain
  kept-fb1 has failed twice, but it is on the keep-list - left in every chain
  `solo`: solo-fb1 has failed twice, but it is the last surviving route - the chain is left as it was
```

## The real config

Run against a copy of the live `/etc/litellm/config.yaml` with the real contents of `__failing__` fed in as
having failed twice - the harshest faithful reading of today's state, since `twice` is normally an
intersection of two sweeps:

```
== the real config, with today's `__failing__` treated as having failed twice
  failing twice: code-local, fast-local, ox-alpha
  chains in the live config: 47
  code-local has failed twice, but it is the local floor - left in every chain
  fast-local has failed twice, but it is the local floor - left in every chain
  old tool: 0 of 47 chains touched
  new tool: 0 of 47 chains touched
```

`0 of 47`, matching the baseline this task was filed against, and identical before and after: the fix
changes nothing that is live. It changes what happens the day one of these three cases becomes real. The
live config was checksummed before and after the whole proof run and never opened for writing.

## `model-prune` was changed too, and decides identically

`model-prune` now calls the shared function instead of owning the only copy. One deliberate difference is
worth recording rather than burying: its last-route test was

```python
elif counts[alias] <= 1 and len(counts) <= 1:
```

which required *both* that the alias have a single deployment and that it be the only alias in the config -
narrower than the same tool's own docstring ("the last remaining deployment of an alias"). The shared
`refusal()` asks only whether anything would still answer afterwards, so a lone alias with two deployments
no longer slips past. Neither test can fire against a config with 76 aliases, and that was checked rather
than assumed - every alias in the live config, old decision against new:

```
  aliases: 76   keep-listed: 0   local floor: 6
  PASS model-prune decides identically for all 76 aliases  -> []
```

`model-prune` is deliberately *not* imported by the proof: it calls `main()` at module level, so importing
it would probe every alias and could prune for real. The two expressions are evaluated side by side
instead, and the files are inspected to confirm each is the one that tool actually carries.

## Why sharing was safe to do

`/usr/local/lib/free-llm/` already exists as this rig's shared-module shelf, `tool_probe.py` already lives
on it, and the tools already import from it with `sys.path.insert(0, "/usr/local/lib/free-llm")`. No new
mechanism was introduced. The two absolute exemptions - local floor, keep-list - are the same question
wherever they are asked and are answered in full by the module. The third is one principle at two levels:
`model-prune` removes an alias from `model_list`, `prune_dead` removes a link from one chain, so each
caller passes `survivors` - what would still answer afterwards - and `refusal()` decides. One function,
three checks, both removers.

`keep_aliases()` resolves the quarantine path at call time rather than binding it as a default, so the
fixture points the whole rig's keep-list at a temporary file and exercises the real function instead of a
stub standing in for it.

Nothing was added to `report.json`: contract §3c ends "Version 2 is the shape above and nothing else", so a
refusal is printed, not reported.

## Verification after the change

```
model-watch --print   all seven lanes answered, nothing written
llm-verify            13 lanes, all answered, EXIT:0
model-prune --help    imports and parses
second patch run      0 file(s) changed
modes preserved       755 model-prune, 755 model-watch, 644 prune_guard.py
```

One thing to note for anyone reading the timestamps: the first `model-watch --print` after the patch showed
`Connection refused` on five lanes. That was `litellm-reload --now --why model-plan`, a reload the planner
had queued at 19:06 and which ran at 19:08 - the restart began before the patch was installed at 19:07:34
and had nothing to do with it. Re-run once the proxy was back: all seven lanes answered.
