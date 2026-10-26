# An autonomous coding agent on free models

A rig where an agent works on real projects around the clock and spends nothing on models. Not "tried it
once, here is a screenshot" — it has been running for months, and this repository is assembled from what
broke in that time rather than from how nicely it was meant to work.

**What is inside:** routing across free providers with fallback chains, a Telegram bridge instead of a web
UI, automatic retirement of models that disappeared, watchers for what went down, and a failure log that
explains the causes.

---

## Numbers, not promises

| | |
|---|---|
| Providers enabled | 5 — Google, Mistral, NVIDIA NIM, OpenRouter (free), local Ollama |
| Models found in their catalogues | 216 |
| Aliases in the router | 55, each with its own fallback chain |
| Spend on models | $0. Paid is enabled separately, with a per-model ceiling |
| Peak load | 771 calls a day on a single alias, 64,000 input tokens per call |
| Machines in the rig | 3: the agent, the model router, the application host |
| Services and scheduled jobs | 33 containers, 15 timers of our own |

The measurements are ours, from our network and our keys. The method is reproducible: `model-probe`,
`oh-model-bench`.

---

## How it fits together

```mermaid
flowchart LR
    U[You, in a Telegram group<br/>one topic = one conversation] --> B[studio-bridge bridge<br/>progress card, buttons, tiers]
    B --> C[OpenHands Canvas<br/>the agent and its sandbox]
    C -->|models| L[LiteLLM<br/>55 aliases, fallback chains]
    L --> P[(Free providers<br/>Google · NIM · Mistral<br/>OpenRouter · Ollama)]
    C -->|tests, builds, deploys| S[ServerKit MCP<br/>whitelisted verbs only]
    S --> A[Application host<br/>your projects]
    M[(Config mirror<br/>MEGA / rsync / S3)] -.->|restore| B
    M -.->|restore| C
```

The one boundary worth knowing before anything else: the agent never gets a shell on the application
host. The ssh key there carries a **forced command**, so what reaches the machine is a list of verbs
(`sk-run tests|e2e|npm|migrate|status`), not a terminal.

---

## Why this is not "another homelab repository"

### Free models break differently from paid ones

They do not get more expensive — they **disappear**. A provider drops a model from its free tier and the
fallback chain quietly performs worse until somebody notices. Hence `model-prune`: it checks every alias
daily and retires the dead ones.

The rule arrived at painfully:

> **A timeout never counts as death.**

The very first dry run nearly cut the two strongest free models — they take 2 to 7 minutes to warm up
from cold. A dead model answers **fast and unambiguously**: 404, 410, `no such model`. A live but busy one
stays silent. What is retired goes to quarantine with a reason and comes back with one command.

### A log of failures

`log.md` — dated entries about what broke and why. A few examples:

- **MCP tools are frozen when a conversation starts.** Fix the server, and a conversation that started
  during its restart stays without tools **forever**. The agent reports "the integration does not exist",
  and for it that is true. Only a new conversation cures it; now it warns about this at creation time.
- **The editor writes through a temporary file and `rename`, and `rename` does not apply the directory's
  default ACL.** A file saved by the agent gets `0600`, php-fpm under another uid cannot read it — and two
  sites return 500 with a message that says nothing about permissions.
- **Context condensation rewrites the goal.** The summary carries a "what the user wants" field, it lags
  behind reality, and once came out empty. The agent dutifully worked on the **old** task. It turned out
  `keep_first: 24` does not protect the task — it pins the **first** one.

That kind of thing usually does not get published. It is exactly where the value is.

---

## What this does not do

- does not mount the project storage or create the mirror — that is a precondition, not a step;
- does not create DNS or routes for dev domains;
- does not issue tokens: the bot, the router and the providers are registered by hand;
- does not start dev servers automatically — deliberately: a development server should not come back to
  life without a person knowing.

---

## Where to start

```bash
SETUP-NEW-RIG.md     # the runbook: what to register, install and configure
./bootstrap.sh       # from a mounted mirror to a working oh-provision
oh-provision         # deploy the stacks from the mirror (dry run by default)
rig-inventory        # what runs where, and which scripts nothing references any more
```

Addresses in the examples are placeholders (`<host>`). The real ones come from `/etc/rig.conf`: one file
per rig, everything else reads it.

Not sure a word means what you think it means — see the glossary in `SETUP-NEW-RIG.md`. Something behaves
oddly — `TROUBLESHOOTING.md` collects the failures that look like something else.

---

## Credits

Built on [OpenHands](https://github.com/OpenHands/OpenHands),
[LiteLLM](https://github.com/BerriAI/litellm), ServerKit and scripts from
[community-scripts/ProxmoxVE](https://github.com/community-scripts/ProxmoxVE). Model quality indexes:
BenchLM, EvalPlus, models.dev.

Licence: MIT — see [LICENSE](LICENSE).
