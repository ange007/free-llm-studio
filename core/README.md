# free-llm

A gateway that keeps coding agents running on free models, and the tools that decide which free model is
worth running them on.

It is not a model list. Providers give away capacity and take it back, a model that answered yesterday
returns 404 today, and one of them will answer `HTTP 200` with tokens that are not text. So the routing here
is **measured**: each lane is asked the question an agent asks, judged the way an agent needs, and repaired
without anybody watching.

Point Claude Code, opencode, Codex, Cline or Continue at it and they work. Nothing else is required — no
canvas, no bridge, no orchestration.

```
    your agent ──► free-llm ──► the free model that answered a full-size request with a real tool call
                      │
                      └── watchdogs: measure, deny, re-plan, wait for a reset, resume
```

## Why this exists

The numbers below are from one night on one rig; they are the reason every piece of this is here.

* **one allowance behind everything.** NIM serves 81 of our 248 catalogue models on a single quota. When it
  is spent, three lanes with three different names stop at once. That is what fallbacks and capacity
  accounting are for.
* **a model that "works" can be useless.** `gemma-4-26b:free` passed every small probe and died on a 25k
  request: 489 calls, 21.5M tokens, nothing to show. `nemotron-3-nano-omni` answered 200 with
  `<unk><unk>…` for six hours while every counter read success.
* **a model that answers can still not do the work.** `codestral-2508` returns a real tool call in 1.4 s and
  abandons a task in four minutes. Three long tasks proved it in one evening. A probe cannot see that, so the
  policy carries it as knowledge: `agent_unfit`.
* **a rate limit is not a refusal.** The sweep that denies refusing models once denied the only working head
  on 90 rate-limited failures during an outage. The two need opposite actions — one leaves the pool, the
  other is waited for.

## How it fits together

**Lanes are roles, models are measured.** A client asks for a lane — `code`, `review`, `reasoning`, `plan`,
`fast`, `bulk`, and `interactive` for a person's own IDE or assistant (the fastest route above a rating floor,
answered inside 60 s, never shared with a room) — never for a model. Each lane is a chain of a primary and fallbacks; what sits in it changes
whenever the measurements do. `lane` is an alias the guard keeps on a lane that is working. Two more lanes exist only when you mark providers for them: `lead` (a strong model for few,
high-value calls) and `last-chance` (the pay-as-you-go rung of last resort). What a lane is *for* is one table,
`litellm/lane_roles.py`; see [docs/tiers.md](docs/tiers.md).

**The planner builds the chains.** `model-plan` turns the catalogue, the evidence and the policy into every
lane's chain and writes the config; nothing else decides lane membership or order. It is the package
`modelplan` (`litellm/modelplan/`) behind a fixed launcher, and it is installed as one release that is swapped
atomically and can be rolled back (`modelplan-install --rollback`). `model-plan --check` writes nothing and
fails when a lane would have no head; `--apply` builds a proposal and shows the difference; `--apply --write`
installs it.

**Quota is read, not guessed; a long window is paced.** `quota-watch` reads every provider's allowance where
its registry entry says (an endpoint, a file, or an estimate from the spend log) into one state file,
`quota-state.json`. A provider whose window is spent is not asked until its reset (`quota_gate`, a proxy
callback), and `quota-replan` brings it back, and re-plans once, when the reset has passed. A window longer
than a day is *paced*: when today's share of it is used the provider is held until the next day starts, so a
monthly allowance is not spent in an afternoon. A non-streaming request whose whole lane is out of capacity
waits, within a bound, for the earliest return instead of failing at once (`lane_wait`; today only for the
caller key names it recognises — see [AGENTS.md](AGENTS.md), "Known gaps"). A room (a key named `room-*`) keeps being
served by the link of its lane that answered last, so it does not move between models and lose the provider's prompt
cache, until that link fails (`room_sticky`; `ROOM_STICKY_CALLERS` names the keys). The planner lists the proxy callbacks the config needs each time it
writes it.

**The owner can favour a model for some days.** `model-favour set <provider:model> --lanes all --days 1 --why "..."` puts a deployment at the
head of the lanes it passes the hard checks for (key, tool calls, context window, a free price class), ahead of every rated model, until the day
it names; `list` and `remove` complete it. It is the one exception to "a secondary signal never outranks the rating": it is the owner's decision
and it has an end date. The plan says which lane carries a favour, until when and why.

**Models with no public rating are measured on our own tests.** `measured_rating.py` takes a free model the
rating sources do not know, and checks it on a fixed set of checkable tasks and review items; a pass makes it an
*audition* link, late in the chain, never the head. It is optional, off by default (`measured-rating.timer`),
and starts in shadow: it records and the planner ignores the result until the policy key
`measured_rating_shadow` is switched off.

**The same port answers the task-analysis door.** Ask for the model `task-analysis` (an alias the planner
writes onto `fast`, so it is a name, not a lane) and the **Task Analysis Engine** answers with a document
instead of a completion: what the task is (five 1–5 characteristics, decomposition, confidence), how it should
be executed (a strategy and its stages, each with the lane it wants), what it found (findings, each marked
`observed` / `inferred` / `unknown`, plus the questions the task left unanswered) and where a premium model
would earn its place. It runs no task and keeps no state; a small configured model does the semantic reading
(`auto` mode asks it only when the heuristic reading needs interpretation), and a host without the callback
degrades to a cheap `fast` completion. See [docs/task-analysis.md](docs/task-analysis.md) and the contract,
section 1b.

**The gateway never notifies; it runs a hook.** A tool with something to say calls `lib/notify.py`, which runs
the command `FREE_LLM_NOTIFY` names, and with none records the notice in `/var/lib/free-llm/notices.jsonl`.
Nothing leaves the host. Settings like this live in `/etc/litellm/hooks.env`, read through `lib/env.py`
(environment first, then that file). See [docs/contract.md](docs/contract.md) §5.

**The registry says what is true, the policy says what you decided.** `litellm/providers-registry.json` holds,
per provider, its endpoint, key variable, how it is paid for, its documented limits and how its quota is read;
53 providers, 11 of them with a plain free tier. Nothing in code is meant to test a provider's name: adding one is a registry
object and a key, and `provider-discover` writes what it serves. (The registry is data: `install.sh`
replaces `/etc/litellm/providers-registry.json` on every run, so an addition that should outlive it goes in this
repository, or on a host in `providers-registry.local.json` beside it, which is laid over the registry by id and never
written by install.) `/etc/litellm/providers.yaml`
is the owner's file — which providers are enabled, which are paid and on or off, lane floors, capacities,
denies with reasons — started from [policy/providers.example.yaml](policy/providers.example.yaml) and
never overwritten by an install. See [docs/policy.md](docs/policy.md).

## What is in here

| | |
|---|---|
| **the gateway** | LiteLLM, answering both the OpenAI and the Anthropic protocol on one port, with the callbacks in `litellm/*.py` loaded from `/etc/litellm` |
| **the policy** | `providers.yaml`: tiers, quality floors, per-provider capacity, denies with reasons, `agent_unfit` |
| **the catalogue** | `model-catalog`: every model we can reach, with what it claims and what we measured |
| **`model-plan`** | builds the chains: primary plus fallbacks, never the same provider twice in a row, and the same model through a different provider first |
| **`model-plan-replay`** | judges a planner change on a past week: steps a planner tree through the gateway's own history (snapshots, spend log as of each step), counts head changes, A-B-A returns, head life and hours lost to failed links, and diffs two trees (several in one run, on one input pass); head quality by exposure; read-only |
| **`model-guard`** | asks each lane a full-size question with tools every pass; denies what answers rubbish, lowers a floor once per window, waits for a reset and resumes by itself |
| **`model-refusals`**, **`model-health`** | deny routes that refuse our request size, and rest routes that break; a rate limit is neither |
| **`model-daily-cap`**, **`quota-watch`**, **`quota-replan`** | allowances, free bands and paid purses, each with its own clock |
| **`provider-discover`**, **`provider-audit`**, **`provider-apply`** | what a provider serves; whether every entry is configured right; apply a provider request a panel left in a directory |
| **`litellm-reload`** and its watchers | a changed lane member goes in live through the proxy's model API (`/model/new`, needs `STORE_MODEL_IN_DB`); restart only for what cannot, drained, coalesced and at most `RELOAD_DAILY_RESTARTS` (6) a day unless urgent; reload before the kernel does (`litellm-memory-watch`); photograph the Prisma engine when it grows (`litellm-engine-watch`) |
| **`workstation-key`** | a virtual key for a laptop: the free lanes only, its own rate limit and budget |
| **`install/manifest.tsv`** | every installable file, where it goes and how; `install.sh` and the tests read it |

## Getting in

Three ways, in order of how much you want to run yourself:

1. **A clean host** — `bash install.sh`. Debian or Ubuntu, one provider key, about five minutes.
   See [SETUP-CORE.md](SETUP-CORE.md).
2. **Docker** — `quickstart/`, one container, no watchdogs.
3. **Somebody else's gateway** — two environment variables. See [SETUP-PC.md](SETUP-PC.md).

Then, from any agent:

```bash
export ANTHROPIC_BASE_URL=http://<host>:4000
export ANTHROPIC_AUTH_TOKEN=<your key>
export ANTHROPIC_MODEL=lane          # follows the guard: always the lane measured to work
claude
```

`lane` is not a model. It is a name the guard re-points at whatever it last measured as working, and never at
a model that abandons tasks. That is the whole idea in one variable.

## What it will not do

* **It will not make a free model good.** It finds the best of what is free right now and tells you plainly
  when that is nothing: the lanes go on limit, with the reset time, instead of pretending.
* **It will not spend money by accident.** A paid provider is registered as paid and arrives switched off. A
  workstation key gets the free lanes only and `403` on the rest.
* **It does not notify.** It runs the hook you name and keeps a local record when you name none; who gets told
  is your business — see [docs/contract.md](docs/contract.md).

## The contract

Anything built on this reads a few files and two endpoints, and all of them are versioned:
[docs/contract.md](docs/contract.md). `usage.json` says what was spent against which ceilings; `guard.json`
says what each lane is doing and whether to hold. Each carries `version`, and a consumer that reads a
version it does not know is expected to stop rather than guess.

## Working on it

Coding agents and people changing this repository: read [AGENTS.md](AGENTS.md) first. The checks are plain
scripts — `python3 tests/<name>.py` for each file there, `bash tests/smoke-install.sh` for a fresh install into
a temporary root, `bash tests/private-refs.sh` for references to anyone's private tree. CI runs all of them
([.github/workflows/checks.yml](.github/workflows/checks.yml)).

## Branches

| Branch | What it is | How it moves |
|---|---|---|
| `future` | The development line: every change lands here. | Fast-forward or `git merge --squash` of your branch, then `git push origin future` |
| `main` | The release/public line. | A release: `git push origin <sha>:main` for a tested commit already on `future` |

Work on a branch cut from `origin/future`. A deployment that pins the core (the studio's `core.pin`) pins only a
commit on `main`, so a change reaches a deployment only after it is released. The server repository enforces this
with a `pre-receive` hook; each refusal is one line starting `branch-guard: REFUSED`:

| Refusal | Fix |
|---|---|
| `future only fast-forwards` (or `main`) | `git fetch origin`, rebase or merge your work onto `origin/<branch>`, push again. History is never rewritten. |
| `<branch> is never deleted` | Nothing to fix: both branches are permanent. |
| `main must point at a commit already in future` | Merge into `future` first; then release that tested commit to `main`. |

### Publishing a signed tag

`tools/release publish vX.Y.Z` freezes one signed tag object before verifying it: the tag's object ID is read
once, and that object is what is verified, pushed to the mirror, pushed to the upstream, and read for the
release notes. A tag that moves on this machine mid-run cannot change what is published or what the notes say.
Both endpoints are resolved once, before anything is written, and each push and each `gh` call is bound to the
one endpoint that was resolved: a push URL changed after the mirror accepted cannot redirect the upstream
push, and `gh` is asked about the repository that was validated. Publication is atomic per endpoint, so the
mirror must have exactly one push URL and support atomic pushes; a destination git cannot bind to a single
endpoint (several push URLs, a URL a configured `insteadOf`/`pushInsteadOf` would rewrite, or a URL git cannot
carry on a command line) is refused before writing, not guessed. `RELEASE_UPSTREAM` follows the same rule:
unset or empty publishes to the mirror only, and otherwise it must be a GitHub.com HTTPS or Git SSH URL or a
remote with exactly one GitHub.com push URL. After the mirror accepts publication, the tool pushes the same
signed tag object upstream and checks its object ID through GitHub before accepting or creating a release with
the tag's signed notes (the SSH signature block stripped).

Exit `0` means all requested steps succeeded, `1` means a step failed, and `2` means publication was refused
before writing. If a later step fails, earlier steps stay published. Fix the reported problem and rerun with
the same tag and destinations. A matching tag and an existing published GitHub release can be reused; a
conflicting tag is never overwritten, and a draft or prerelease requires operator review.
`tools/release withdraw` reconciles the mirror's publication state before recording a withdrawal: a tag
published on the mirror is refused even when the local marker is missing, and a mirror that cannot be checked
stops the withdrawal. A withdrawal recorded locally but not yet on the mirror is finished by rerunning it with
the same mirror; a conflicting marker on the mirror is never rewritten.

## Where things are

| | |
|---|---|
| [SETUP-CORE.md](SETUP-CORE.md) | installing the gateway on a clean host |
| [SETUP-PC.md](SETUP-PC.md) | pointing a coding agent on a workstation at one |
| [AGENTS.md](AGENTS.md) | the rules for whoever changes this repository |
| [docs/contract.md](docs/contract.md) | what a consumer may rely on, and what happens when it changes |
| [docs/policy.md](docs/policy.md) | every key in `providers.yaml` and what it buys |
| [docs/tiers.md](docs/tiers.md) | what a lane is, and how a model earns a place in one |
| [docs/watchdogs.md](docs/watchdogs.md) | what runs on a timer, and what each one may change |
| [docs/providers.md](docs/providers.md) | what each provider gives and what it costs (a dated snapshot; the registry is current) |
| [docs/models.md](docs/models.md) | the quality index and the tool-calling measurements behind it, and the mistakes found building it |
| [install/manifest.tsv](install/manifest.tsv) | what `install.sh` lays down, file by file |
| [litellm/providers-registry.json](litellm/providers-registry.json) | the provider registry |
| [policy/providers.example.yaml](policy/providers.example.yaml) | the policy to start from |
| [SECURITY.md](SECURITY.md) | what this assumes, and where it is weak |

## Licence

MIT. See [LICENSE](LICENSE).

### Third-party data

The quality index (`litellm/quality-index-build`) downloads model ratings from
[BenchLM.ai](https://benchlm.ai) at install and refresh time. This repository ships the code that
fetches them, never the data. BenchLM's data was CC BY-NC 4.0 (non-commercial) when last read on
2026-09-23, and BenchLM says building a product on it requires a licence from them. Personal and
non-commercial use of this gateway is fine with attribution: ratings from BenchLM.ai. Commercial use
needs BenchLM's licence, or the fetcher switched off, which leaves the other rating sources and a
thinner index.
