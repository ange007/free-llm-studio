---
id: rig-panel-06-providers-and-limits
project: free-llm
source: decision
severity: major
evidence:
  - "2026-09-08 22:15 UTC: `code`, `review` and `reasoning` all answered HTTP 429 (NIM throttled, OpenRouter free band spent - `X-RateLimit-Remaining: 0`, reset 00:00 UTC), leaving only `plan` on a model in `agent_unfit`; the follower held the work and the panel refused to resume a room, correctly - but no amount of routing could fix it"
  - "adding a provider today means: a key into /etc/litellm/.env on LXC 104, a basket in model-catalog, limits into providers.yaml (provider_rpm/provider_tpm/provider_request_cap), and sometimes PREFIX/KEY_ENV/API_BASE in model-plan - four files on a host reachable only over ssh"
  - "free-claude-code (github.com/Alishahryar1/free-claude-code) wires ~50 providers and configures every one of them from a local admin UI; that is the one thing it does that we cannot"
acceptance: "a provider can be added and given its limits from the dashboard, without ssh: the key never appears in a log or in the mirror in clear text, the change is visible in providers.yaml with who/when/why, and `model-plan --check` runs against it before anything is written"
generated_by: decision
state: done
---

# Adding capacity should not need ssh

The routing is the part of this rig that works. Tonight proved the part that does not: three lanes at 429 at
once, because they are three names for two allowances, and nothing in the policy can invent tokens. The
answer is more providers - and adding one is currently a four-file operation on a host that only answers ssh.

`free-claude-code` is the comparison worth being honest about.

**What it does better than us: one screen per provider.** Fifty providers, each with its env variable, all
set from a local admin UI, plus a fallback list and a reasoning-effort selector. Adding a key there is a text
field, not an ssh session.

**What it does worse, and why it is not the base.** Its routing is a model list with a fallback chain: no
quality floor, no capacity accounting, no per-model daily caps, no measurement, nothing that notices a model
answering 200 with tokens that are not text. We would also lose what LiteLLM already gives us and its Python
shim does not: the spend log in Postgres that **every** watchdog here reads (`model-refusals`,
`model-daily-cap`, `model-usage-json`, and the guard's traffic-first check), virtual keys with per-key model
allowlists and budgets (measured: a workstation key gets `403 key not allowed to access model` on a paid
lane), and both protocols on one port (measured: `/v1/messages` answers Anthropic, `/v1/chat/completions`
answers OpenAI). Rebuilding on their base would mean trading a measured router for a static one to gain a
form.

So: **take the provider list, not the implementation** (`rig-model-04-more-free-capacity`), and build the one
screen ourselves, on the panel we already have.

## Design

The hard part is not the form, it is the write path. The panel runs on the devtools host; the gateway holds
the keys and the master key, and the rule has been that nothing reaches into the gateway from outside. So the
seam stays one-directional, like `guard.json` but in reverse:

```
panel (109)                                     gateway (104)
  operator fills the form
  -> writes a request file into the mirror        provider-apply.timer (every 2 min)
     /mnt/mega/.../requests/<id>.json               reads the request, validates it,
     (key encrypted to the gateway's public key)    applies it, writes <id>.result.json
  <- reads the result, shows it on the page       and deletes the request
```

* **the key never travels in clear text.** The gateway holds an age/ssh keypair; the panel encrypts the key
  field to the public half before writing the request. The mirror is synced by MEGA - a clear-text key in it
  would be a key in someone's cloud.
* **the gateway pulls.** No new inbound port, no ssh from the panel, nothing to authenticate; the worst a
  bad request can do is fail validation.
* **the applier validates before it writes**: the provider must be one of a known registry (name, env
  variable, LiteLLM prefix, api base), the caps must be numbers in a sane range, and `model-plan --check`
  runs first - its output goes into the result file, so the operator sees which tiers would change **before**
  approving the write.
* **every change is attributed.** `providers.yaml` gets the comment we already write by hand: what changed,
  when, from the panel, and the request id.

## Work

1. `docs/providers-registry.json` - the known providers: display name, env variable(s), LiteLLM prefix, api
   base, whether free, where its limits are published. Seeded from the ~50 in free-claude-code, but only the
   ones we would actually use (see `rig-model-04` for the ranking).
2. `provider-apply` on 104 + timer: read request, decrypt, validate against the registry, write `.env` and
   `providers.yaml`, run `model-catalog` then `model-plan --check`, write the result. Never restarts the
   proxy on its own - a write is followed by the operator pressing the existing apply path.
3. Panel: a **Providers** block - each registry entry with `key present / absent`, today's spend and cap from
   the usage snapshot, and a form for the key and the three caps. Reuses the confirm-and-post pattern the
   room and demo buttons already use.
4. The same block shows what the policy says about each provider (`provider_rpm`, `provider_tpm`,
   `provider_request_cap`, `flat_rate_providers`, `paid_fallback_only`) so limits are edited where they are
   read.

## Acceptance

* a provider added from the dashboard appears in `model-catalog.json` and `providers.yaml`, and the key is in
  `/etc/litellm/.env` on 104 only;
* the mirror never contains the key in clear text - proven by grepping the request file for it;
* `model-plan --check` output is shown before the write is confirmed;
* a malformed request (unknown provider, absurd cap, missing field) is refused with a readable reason in the
  result file and changes nothing;
* the existing hand path still works - nothing here removes the ability to edit the files over ssh.

## Boundary

No change to routing, floors, or how a tier is chosen. This task changes **who can add capacity and from
where**, not what the router does with it.

## Closed 2026-09-08

The acceptance asks for four things. Each one, with the output:

**A provider can be added and limited from the dashboard, without ssh.** The panel writes a request into the
mirror, the gateway pulls it - nothing pushes - and `provider-apply` validates it against the registry
before touching anything. Two actions were added today because the page could only ever *add*:

```
{"provider": "cerebras", "action": "remove"}
  -> would forget CEREBRAS_API_KEY; would take `cerebras` out of enabled, free_providers and paid
{"provider": "lmstudio", "action": "set_base", "api_base": "http://127.0.0.1:1234/v1"}
  -> would set LM_STUDIO_BASE_URL to http://127.0.0.1:1234/v1
{"provider": "lmstudio", "action": "set_base", "api_base": "https://api.example.com/v1"}
  -> refused: a local provider must point at a private address; api.example.com is not one
```

Removal keeps the catalogue basket and the measurements: they cost real requests, and `enabled` is what
routes.

**The key never appears in a log or in the mirror in clear text.** It is encrypted to
`provider-request.pub`, whose private half never leaves the gateway; the request in the mirror holds
ciphertext, and the tool reports `set CEREBRAS_API_KEY` rather than its value.

**The change is visible in providers.yaml with who/when/why.** Written as data rather than comments, because
every tool here rewrites this file through `yaml.safe_dump` and comments do not survive:

```
provenance:
  ollama:
    when: 2026-09-08 21:25
    by: provider-apply
    why: endpoint set from the panel: http://127.0.0.1:11434
```

**`model-plan --check` runs against it before anything is written.** The flag did not exist - it was named
three times in this file and called in one code path, doing nothing. It now builds the proposal, writes
nothing, and exits non-zero if a lane would have no head:

```
  bulk         google/gemma-4-26b-a4b-it:free
  code         moonshotai/kimi-k3
  fast         codestral-latest
  plan         nvidia/nemotron-3-super-120b-a12b
  reasoning    inclusionai/ling-3.0-flash-sante:free
  review       moonshotai/kimi-k3
  every tier has a head; nothing was written
```
