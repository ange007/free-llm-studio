---
id: rig-panel-81-one-lane-reads-on-in-limits-and-off-in-services
project: free-llm
source: owner-report
severity: minor
evidence:
  - "The owner's report: the dashboard's `Сервіси за добу` card shows `opencode-go` as switched off while
    the `Ліміти` card shows the same lane switched on. Confirmed against the mirror the live panel reads
    (`/mnt/mega/free-llm/devtools-stacks/litellm/`, which is this repo's own tree - `review-server.service`
    on 109 runs `/usr/local/bin/review-server`, `projects from /mnt/mega`): `usage.json`'s allowance row is
    `{\"provider\": \"opencode-go\", \"enabled\": false, \"free\": false, \"calls\": 829}` while its three
    `limits.rows` for lane `opencode-go` all read `\"enabled\": true`. The lane carried 829 calls that day,
    so \"off\" was not merely cosmetic - it described a lane that was visibly working."
  - "The two cards do not disagree about a number, they disagree about which key names the lane.
    `model-usage-json`'s `allowances()` names it by the policy's own name through its `AS_POLICY` map
    (`\"openai\": \"opencode-go\"`), so `r.provider` is `opencode-go`. `docs/providers-registry.json` names
    it `\"id\": \"opencode\"` with `\"allowance\": \"opencode-go\"` - and of 49 registry entries only three
    have `allowance != id` (`nvidia_nim`→`nim`, `openrouter`→`openrouter-free`, `opencode`→`opencode-go`),
    the other two of which are free lanes."
  - "`dash_providers()` (review-server:4456-4504) already resolved that correctly for its own use: it read
    `item.get(\"allowance\") or item[\"id\"]` twice, once to find the lane's traffic and once to set
    `paid_on` from `providers.yaml`'s `paid:` block (`opencode-go: true`). But the row it published carried
    only `\"id\": \"opencode\"` - the resolved name was recomputed inline, used, and thrown away."
  - "So `drawServices()` (review-server:7370-7374) built `paidState` keyed by `row.id` (`opencode`) and
    looked it up as `paidState[r.provider]` (`opencode-go`). The lookup missed, `known` fell back to `{}`,
    and the status cell fell through to its second source: `known.paid_on === true || r.enabled === true`.
    `r.enabled` is `allowances()`'s own flag, and it answers a different question - `key in
    rules[\"enabled\"]`, providers.yaml's top-level list of free auto-routed providers, which a paid
    subscription lane is rightly absent from. Two independently-sourced answers to one question behind a
    `||`, which is the same shape as rig-panel-80's `waiting` state."
  - "`Ліміти` never had the bug because it never takes that route: `model-usage-json`'s `policy()` builds
    each purse row with `\"enabled\": paid_lanes.get(\"opencode-go\")`, keyed by the same string that
    produced the row. One lookup, one name, no indirection - which is why it was the half that was right."
acceptance: "Both cards answer the same thing for `opencode-go`, checked against the live mirror's own
  `usage.json`, `providers.yaml` and `providers-registry.json` rather than a fixture. Replaying both code
  paths verbatim over those files: before, `Ліміти` = `ON, ON, ON` and `Сервіси за добу` = `paid lane ·
  OFF`; after, `Ліміти` = `ON, ON, ON` and `Сервіси за добу` = `paid lane · ON`. The same replay over all
  ten allowance rows shows exactly one changed (`opencode-go`) and nine unchanged, so the fix moves the row
  that was wrong and nothing else."
generated_by: claude-opus-5
---

# One lane reads on in Ліміти and off in Сервіси за добу

## What disagreed

`opencode-go` is the paid subscription lane. `providers.yaml` says `paid: {opencode-go: true}`; the purse
watcher says the rolling window is at 100%, the weekly at 84%, the monthly at 73%; the gateway put 829
calls through it that day. Every source agrees the lane is on and working. The `Ліміти` card said so. The
`Сервіси за добу` card said it was off.

## Why

Not a stale read and not two different files - one name, spelled two ways, and a fallback that hid it.

The registry calls this provider `opencode`. The policy and the usage snapshot call it `opencode-go`. The
registry itself carries the mapping (`"allowance": "opencode-go"`), and `dash_providers()` used it
correctly - twice, inline, in two separate expressions - to find the lane's traffic and to compute
`paid_on: true`. What it never did was publish the resolved name. The row went out to the page keyed
`"id": "opencode"` only.

`drawServices()` then keyed its `paidState` lookup by `row.id` and searched it with `r.provider` - the
snapshot's name, `opencode-go`. Miss. `known` became `{}`, `known.paid_on` became `undefined`, and the cell
fell through to the second half of its own `||`:

```js
const on = known.paid_on === true || r.enabled === true;
```

`r.enabled` looks like a synonym and is not one. It is `allowances()`'s `key in rules["enabled"]` -
membership of providers.yaml's *top-level* `enabled:` list, which is the set of free providers routed
automatically. A paid subscription lane is correctly not in it. So the fallback answered "is this a free
auto-routed provider" (no) to a cell asking "is this paid lane switched on" (yes), and printed off.

This is rig-panel-80's shape exactly: one fact, two independently-sourced answers, an `||` between them,
and the weaker source silently winning whenever the stronger one fails to resolve. Only three of 49
registry entries have `allowance != id`, and the other two are free lanes that return at the `if(!paid)`
branch above before the lookup is ever consulted - which is why this was invisible on every row but one.

## The fix

The resolved name is computed once and published, so both sides key on it instead of each deriving it:

- `devtools-stacks/host-scripts/review-server`, `dash_providers()`: `alias = item.get("allowance") or
  item["id"]` is computed once, reused for both lookups that previously recomputed it inline, and carried
  out on the row as `"allowance": alias`.
- same file, `drawServices()`: `paidState` is keyed by `row.allowance || row.id`, which is the name
  `usageData.allowances` is already keyed by.

The `||` fallback on `r.enabled` is left in place deliberately. It is harmless once the lookup resolves,
and removing it is a second change to a second question (whether that field should be named `enabled` at
all, given it means "free and auto-routed") - filed separately rather than folded in here.

## Verified

Against the live mirror's own files, not a fixture - `devtools-stacks/litellm/usage.json`,
`providers.yaml` and `docs/providers-registry.json`, the three the running panel reads:

```
registry entry  : id="opencode"  allowance="opencode-go"
providers.yaml  : paid["opencode-go"]=true
usage allowances: provider="opencode-go" enabled=false free=false calls=829
usage limits    : 3 rows, enabled=[true,true,true]

"Ліміти"          : purse: rolling -> ON, purse: weekly -> ON, purse: monthly -> ON
"Сервіси" OLD key : paid lane · OFF
"Сервіси" NEW key : paid lane · ON
```

Replayed over all ten allowance rows the snapshot carries, exactly one changes (`opencode-go`, OFF→ON) and
nine are untouched.

`ast.parse` passes on the whole file and `node --check` on each of its five extracted page scripts.

Not done in this pass: deploying to 109. `mcp__Proxmox__execute_container_command` on that container
enforces a command allowlist that rejects `cat`, `curl`, `grep` and every other content-producing command
(only `ls -la`, `systemctl status` and two fixed files answer), and this machine's ssh key is not in the
host's `authorized_keys`. The verification above is against the identical files the service reads, but the
running process still has the old code until somebody with a broader-allowlisted route installs it.
