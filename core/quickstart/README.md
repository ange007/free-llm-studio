# Quickstart — one container, five minutes

This is the smallest thing in the repository that answers: the proxy, one config file, one provider key.
No systemd, no database, no watchdogs. It exists so a reader can see both protocols working before
deciding whether the rest is worth installing.

If you want the measured routing — the part that makes a free model usable — you want
[../SETUP-CORE.md](../SETUP-CORE.md) on a host instead. The difference is not cosmetic; see the bottom of
this page.

## What you need

* docker with compose;
* at least one provider key. What each provider gives and what it costs is in
  [../docs/providers.md](../docs/providers.md); Google AI Studio is the fastest to obtain.

## Run it

```bash
cd quickstart
cp .env.example .env
$EDITOR .env                 # a master key and one provider key
docker compose up -d
docker compose logs -f litellm
```

Then, both protocols against the same port:

```bash
# OpenAI
curl -s localhost:4000/v1/models -H "Authorization: Bearer $LITELLM_MASTER_KEY" | head -c 200

# Anthropic
curl -s -X POST localhost:4000/v1/messages \
  -H "x-api-key: $LITELLM_MASTER_KEY" -H "anthropic-version: 2023-06-01" \
  -H "Content-Type: application/json" \
  -d '{"model":"code","max_tokens":25,"messages":[{"role":"user","content":"say ready"}]}'
```

A reply may open with a `thinking` block — the free heads reason out loud, and the answer is in the `text`
block after it. Read the text block, not `content[0]`.

## The three things that go wrong first

**`/v1/models` is empty, or every call fails.** No working provider key. `docker compose logs litellm`
names the provider it could not authenticate with.

**`Invalid model`.** The lane you asked for is not in `litellm.config.yaml`. It has four: `plan`, `code`,
`review`, `reasoning`. The full setup has more, and a `lane` alias that follows the measurements.

**A model answers `404` or `410`.** It was withdrawn. Here you edit the file; on a host,
`model-prune` removes it and `model-plan` re-plans without it. That is the whole argument for the full
setup.

## What this leaves out, deliberately

`litellm.config.yaml` here is hand-written and static, and that is the one difference that matters:

* **nothing measures.** `model-guard` asks each lane the question an agent asks — a full-size request with
  tools offered — and denies what answers prose or non-text tokens. Without it, a model that answers
  `HTTP 200` with rubbish stays at the head of a lane, which is a failure every counter reads as a success;
* **nothing counts an allowance.** `model-daily-cap` and `quota-watch` know when a
  free band is spent and when it resets. Without them, a spent quota looks like a broken gateway;
* **nothing re-plans.** `model-plan` builds the chains from measurements — never the same provider twice in
  a row — and `model-prune` removes what the providers removed;
* **there are no per-agent keys.** Those are rows in LiteLLM's database, which this compose file has no
  Postgres for. Here the master key is the only key, and it opens everything.

One command on a Debian or Ubuntu host gets all of it: `bash install.sh`, in
[../SETUP-CORE.md](../SETUP-CORE.md).
