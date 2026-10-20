# Security

## Reporting

Found something that lets a client do more than it should? Open an issue with the *shape* of the problem
and no live values, or write to the address in the repository owner's profile if the details are sensitive.

## What this gateway assumes

**The master key never leaves the gateway host.** It opens every route, including the paid ones, and has no
ceiling. It lives in `/etc/litellm/.env` at mode `0600` and `install.sh` generates it there. Anything that
travels — a laptop, a CI job, another machine — gets a virtual key from `workstation-key` instead: the free
lanes only, its own rate limit, its own budget, revocable. A key naming a model outside its list gets `403`.

**A paid provider arrives switched off.** Everything in the `paid:` map of the policy starts `false`. The
one mistake in that file which arrives as an invoice is a paid provider *absent* from the map, because an
absent provider is treated as free capacity — `provider-audit` checks for exactly that.

**A public provider sees your prompts.** That includes whatever a coding agent read on your disk before
sending it. Which providers are allowed is a policy decision in `providers.yaml`, and a model that trains on
submitted data can be denied there by name.

**No key is ever printed.** The tools report a key's *presence*, its variable name and its length. If you
find one printing a value, that is a bug worth reporting under the heading above.

## Known weaker spots

- **The gateway binds `0.0.0.0:4000` by default**, because the point of it is to answer a workstation.
  There is no TLS and no authentication beyond the key. Put it on a private network, or behind something
  that terminates TLS, before it faces anything else. `LITELLM_BIND` narrows it.
- **The spend log is a Postgres database with a generated password in `/etc/litellm/.env`.** If that file
  is readable, so is the database and so is the master key. `install.sh` sets `0600`; nothing re-checks it
  afterwards.
- **`/etc/litellm` is a git repository** once `litellm-snapshot` has run, so its history holds every
  version of the policy and the config. It does not hold `.env`, but treat the directory as secret.
- **The watchdogs edit the policy while running as root.** They mark every change (`# auto: model-guard`),
  date it and keep the value they started from — but a bug there is a bug with root and a live routing
  table. `--dry-run` exists on the ones that change things, and it is the right first move.
- **`FREE_LLM_NOTIFY` is executed.** Whatever you name there runs as root with the message as its argument.
  Point it at a script you wrote.
