# Quickstart — one machine, ten minutes

The full rig is three machines that restore themselves from a configuration mirror. That is right once
it runs, and wrong as a first step: nobody has a mirror before they have a rig. This directory is the
other end — docker, one host, an agent you drive from Telegram.

## What you need first

* docker with compose, 8 GB RAM free;
* a Telegram bot: [@BotFather](https://t.me/BotFather) → `/newbot`, then `/setprivacy` → **Disable**
  (without that the bot never sees messages inside topics);
* a supergroup with **Topics** enabled — one topic will be one conversation;
* at least one model provider key. Which are worth having, with their real limits, is in
  [../providers.md](../providers.md). Google AI Studio is the fastest to obtain.

## Run it

```bash
cd quickstart
cp .env.example .env
$EDITOR .env                 # bot token, PROJECTS_ROOT, one provider key, four random secrets
docker compose up -d
docker compose logs -f studio-bridge
```

Wait for `вебхук: слухаю порт 8099` in the log — the bridge is listening and the canvas will push
events to it.

Then in your group:

| Step | What you send | What should happen |
|---|---|---|
| 1 | `/id` to the bot | it replies with your chat id — put it in `TG_ALLOWED_CHATS`, `docker compose up -d` again |
| 2 | `/new` in a fresh topic | a conversation is created; the topic is now bound to it |
| 3 | `/tier` | the model tiers are listed — that means LiteLLM is reachable |
| 4 | any task, in your own words | a progress card appears and updates as the agent works |

## The three things that go wrong first

**The bot is silent.** Privacy Mode is still on in BotFather, or `TG_ALLOWED_CHATS` is empty — which
lets nobody in, deliberately. `docker compose logs studio-bridge` shows the refused id.

**`/tier` shows nothing.** LiteLLM has no working provider key. `docker compose logs litellm` names the
provider; `curl -s localhost:4000/v1/models -H "Authorization: Bearer $LITELLM_MASTER_KEY"` lists what
it does have.

**The agent answers in the wrong language.** It mirrors the language you write in. To pin a fallback for
the one case with nothing to mirror, set `DEFAULT_LANG` from the panel's settings page — don't hand-edit
a prompt file, see "What to adapt to yourself" in [../SETUP-NEW-RIG.md](../SETUP-NEW-RIG.md).

More symptoms, and the causes that hide behind them, in [../TROUBLESHOOTING.md](../TROUBLESHOOTING.md).

## What this leaves out

Deliberately, so the first run is small:

* **running tests and builds on a separate machine.** Here the agent edits files; it does not deploy or
  run your suite on an application host. That is ServerKit with a forced-command ssh key — the security
  boundary described in [../SECURITY.md](../SECURITY.md);
* **the configuration mirror** and restore-from-nothing (`oh-provision`);
* **the watchers**: dead-model retirement, daily quota parking, site monitoring, spend guards;
* **model selection from measurements.** `litellm.config.yaml` here is hand-written and static. The full
  rig measures providers and rebuilds the routing from what it found — that is `model-refresh`, in
  [../SETUP-NEW-RIG.md](../SETUP-NEW-RIG.md), section 4c.

Each of those is one command from the repository root, and each can be run months later:

```bash
./setup.sh                       # what is here now, and what every step would do
./setup.sh add mirror --apply    # configuration backup, and restore-from-nothing
./setup.sh add app-host --apply  # tests and deploys on a second machine (ServerKit)
./setup.sh add watchers --apply  # dead models, spent quotas, downed sites
./setup.sh verify                # everything that can answer, answering
```

Nothing here has to be undone first: the same stacks, with the mirror and the second host added.
