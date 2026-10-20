---
id: rig-model-2026-09-22-the-ollama-address-is-written-in-four-places-and-the-panel-sets-a-fifth
project: free-llm
source: measurement
severity: moderate
evidence:
  - "Found while moving the local model out of the gateway container on 2026-09-22. Where the gateway
    gets Ollama's address, read off the live host:
    (1) `config.yaml` - `code-local`, `fast-local`, `agent` carry `api_base: http://localhost:11434`;
    `bulk-fb5`, `fast-fb5`, `plan-paid-fb2` carry none and fall to LiteLLM's own default, the same;
    (2) `model-catalog:204,215` - `http://localhost:11434/api/tags` and `/api/show`, hard-coded;
    (3) `providers-registry.json:161` - `\"api_base\": \"http://127.0.0.1:11434\"`, which model-plan copies
    into `API_BASE[basket]` (model-plan:1010-1013);
    (4) `model-bootstrap:128` - `os.environ.get(\"OLLAMA_API_BASE\", \"http://127.0.0.1:11434\")`."
  - "And the panel's 'set endpoint' (provider-apply `set_base`) writes a fifth: `OLLAMA_BASE_URL` into
    /etc/litellm/.env, the name the registry lists under `env`. A grep of the repository finds no reader
    of `OLLAMA_BASE_URL` other than the registry that names it - so a user who changes the endpoint from
    the panel is told `set OLLAMA_BASE_URL to ...`, `the endpoint answered`, `enabled` - and routing does
    not change."
  - "The move itself did not need this fixed: the gateway's loopback :11434 is now forwarded to the
    model host by `ollama-remote.socket` (systemd-socket-proxyd), so every one of the four keeps working.
    That is the right shape for a migration and the wrong one for a setting - a reader of LOCAL-MODEL.md
    with a remote Ollama from day one has no single place to say where it is."
acceptance: "one variable - the registry's `OLLAMA_BASE_URL` - is what model-plan, model-catalog and
  model-bootstrap read, and what the generated config's ollama deployments carry as api_base; proven by
  setting it from the panel to a second address, re-running model-plan, and seeing every ollama
  deployment and the catalogue's tag read follow it - then setting it back."
generated_by: measurement
proposed_on: 2026-09-22
---

# The Ollama address is written in four places, and the panel sets a fifth

The panel has an endpoint field for local providers. It accepts a URL, checks that something answers
there, says it enabled the provider - and changes an environment variable that no tool reads.

This did not block the move of the local model to its own container, because the move forwarded the old
address rather than changing it. It will block the next person who runs Ollama somewhere other than the
gateway's own loopback from the start, which is exactly what LOCAL-MODEL.md now recommends.

Fix: one reader function, `ollama_base()`, returning `OLLAMA_BASE_URL` from the gateway env with the
registry's `api_base` as fallback. model-plan's `API_BASE` fill, model-catalog's two GETs and
model-bootstrap's `OLLAMA_BASE` all call it. `OLLAMA_API_BASE` stays accepted as an alias for one
release, because it is what LiteLLM itself reads.

## Done 2026-09-23

Patch: `rig/.the-ollama-address-is-one-variable.py`. It adds one reader, `ollama_base()`, with the same
text in `model-plan`, `model-catalog` and `model-bootstrap`. The reader checks, in order:
`OLLAMA_BASE_URL` from `/etc/litellm/.env`, the process env, the `OLLAMA_API_BASE` alias, the
registry's `api_base`, and finally `127.0.0.1:11434`.

- `model-plan` writes `api_base: ollama_base()` on every `ollama/` and `ollama_chat/` row, including the
  hand-written ones, just before the key gate. It prints `ollama: N deployment(s) carry <addr>`.
  `basket_of_entry` and `baskets_of_entry` compare a row against the registry entry's effective endpoint.
- `model-catalog` reads `/api/tags` and `/api/show` from `ollama_base()` and prints the address
  (`ollama: tags read from ...`) on stderr.
- `model-bootstrap` sets `OLLAMA_BASE = ollama_base()` and `API_BASE["ollama"] = OLLAMA_BASE`. It is
  not installed on the gateway, so the patched copy was run from /tmp.

Proof on the gateway (LXC 104):

1. The first address was `.env` `OLLAMA_BASE_URL=http://127.0.0.1:11434`. `model-plan --apply` printed
   `ollama: 6 deployment(s) carry http://127.0.0.1:11434 (6 changed)`. The proposal gave all six rows
   that address, including `code-local`, `fast-local` and `agent`, which used to say `localhost`, and
   `bulk-fb4`, `fast-fb4` and `plan-paid-fb3`, which used to carry no address. `model-catalog --provider
   ollama` printed `tags read from http://127.0.0.1:11434`.
2. Then a panel request (`set_base`, `api_base: http://192.168.1.112:11434`) went into
   `/var/lib/provider-requests` and `provider-apply` ran. Result: `set OLLAMA_BASE_URL to
   http://192.168.1.112:11434; ... the endpoint answered: HTTP 200 at /api/tags`.
3. A re-run of `model-plan --apply` printed `ollama: 6 deployment(s) carry http://192.168.1.112:11434
   (6 changed)`, and all six proposal rows carried `.112`. `model-catalog --provider ollama` printed
   `tags read from http://192.168.1.112:11434` and listed 12 models. `model-bootstrap --show` probed
   `.112` and wrote `api_base: http://192.168.1.112:11434` on its three ollama rows.
4. Every tool followed, so the address was kept at `.112`, as agreed, instead of being set back.
   `model-plan --apply --write` installed it. The live `config.yaml` has 6 of 6 ollama rows on `.112`.
   During a `fast-local` call, `ss` showed 1 proxy connection to `192.168.1.112:11434` and 0 to
   `127.0.0.1:11434`. `fast-local` answered HTTP 200; the latency was a model swap on LXC 110 (a direct
   `/api/generate` showed `load_duration` 2.9 s to 34 s), not the address.
5. The Prisma query-engine RSS after the reload was 28-32 MB. `ollama-remote.socket` stays as a safety
   net. `model-probe`, `model-score` and `model-setup` still use the loopback; that is filed as
   `rig-model-2026-09-23-three-probes-still-ask-ollama-on-the-gateways-loopback`.

md5, repo == host: `model-plan` c69e495261dc99d55c6249fc3e8eb966 (this and the subscription patch),
`model-catalog` 4ab1d111f816a3890fcf1e900b45a550. The repo copy now also has the host's User-Agent
block, which was missing before. `model-bootstrap` ca7107969925055947a59722f2b9c977 is repo only.
