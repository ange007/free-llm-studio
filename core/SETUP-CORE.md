# Installing the gateway on a clean host

The transcript in "What the run looks like" is from a real run: a fresh Debian 13 container, 3 GB of RAM, two
cores, one NVIDIA NIM key, nothing else. From an empty container to an answering endpoint took about seven
minutes, most of it installing LiteLLM.

## What you need

* Debian 12/13 or Ubuntu 22.04+, root, ~2 GB of RAM, ~4 GB of disk;
* **one** provider key. Any of these has a free tier: NVIDIA NIM (the widest catalogue), OpenRouter, Google
  AI Studio, Mistral, Groq, Cerebras, SambaNova. More can be added later with `provider-discover`;
* outbound HTTPS. Nothing needs to reach *in*.

## One command

```bash
git clone https://github.com/<you>/free-llm.git && cd free-llm
bash install.sh
```

It asks which provider you have a key for, and nothing else. For CI or a scripted host:

```bash
NVIDIA_NIM_API_KEY=nvapi-… bash install.sh --unattended
```

Flags: `--unattended` reads keys from the environment and asks nothing; `--with-db` adds Postgres and the spend
log (see below; `--no-db` is the default); `--prefix` moves the tools (default `/usr/local`); `--destdir DIR`
lays the files under `DIR` and stops — no packages, no systemd, no root — which is what the smoke test and a
packager use.

## What the installer does

Every step is idempotent, and re-running is the first thing to do after a failure.

1. looks at what is already there (`litellm`, a policy, `.env`) and keeps it;
2. installs `python3 python3-pip python3-venv python3-yaml curl jq openssl` and, with `--with-db`, Postgres;
   then LiteLLM, with `uv`, in its own environment;
3. lays down the files **listed in [`install/manifest.tsv`](install/manifest.tsv)**. That file is the only list:
   one row per file with its destination, mode and role, and the installer holds no other;
4. generates a master key, takes your provider key, reads the catalogue (`model-catalog`) and asks each provider
   you hold a key for what it serves (`provider-discover`);
5. plans the lanes: `model-plan` when there is something measured, otherwise `model-bootstrap` writes a starter
   config from what the providers claim;
6. starts `litellm`, waits for `/health/readiness`, and proves the OpenAI and the Anthropic endpoint both answer;
7. only then enables the watchdogs, because a timer firing into a proxy that is not up writes an alarming
   journal entry for nothing.

### Where the files go

| role in the manifest | destination | what it is |
|---|---|---|
| `tool` | `/usr/local/bin` | the `model-*`, `provider-*`, `quota-*`, `litellm-*` and `llm-*` commands, `workstation-key` |
| `module` | `/etc/litellm` | python modules — the proxy's `PYTHONPATH`: the callbacks it loads (`strip_thinking`, `lane_wait`, `quota_gate`, …) and what the tools import beside themselves |
| `lib` | `/usr/local/lib/free-llm` | stdlib helpers the tools import: `filestore`, `envfile`, `env`, `notify`, … |
| `planner`, `launcher` | `/usr/local/lib/free-llm/modelplan`, `/usr/local/bin/model-plan` | the planner as one release, swapped atomically by `modelplan-install`; the launcher never changes |
| `data` | `/etc/litellm` | the provider registry and `rating-set/`, replaced on every install |
| `seed` | `/etc/litellm` | `providers.yaml` and `hooks.env`: written once from the examples, **never overwritten** |
| `unit` | `/etc/systemd/system` | services and timers; the manifest's `enable` column says which are turned on |

### Connecting OpenCode Task Assessment

On a gateway where the core is installed, enable the optional
`task-assessment-http.service`. Its first start generates a private
`assessment-token` in the gateway settings directory. Later starts retain that
token. An explicitly supplied bearer or token file takes precedence.

```bash
sudo systemctl enable --now task-assessment-http.service
```

With the plugin already linked, run `connect-assessment.ps1` from its checkout
using an existing trusted SSH login authorized to run
`sudo -n /usr/local/bin/task-assessment-http --export-token`. To use an existing
WSL SSH configuration and keep the gateway service on loopback:

```powershell
$script = (Resolve-Path -LiteralPath .\connect-assessment.ps1).ProviderPath
powershell.exe -NoProfile -ExecutionPolicy Bypass -File $script -AssessmentHost operator@gateway.example.invalid -WslDistribution Ubuntu -Tunnel
```

For a gateway with an HTTPS endpoint, pass its full
`-AssessmentUrl` instead of `-Tunnel`. The command verifies a heuristic
request before storing the endpoint and bearer together in a private file in
the Windows user profile. Restart OpenCode to load the saved connection.
When configured, the plugin recreates the WSL SSH tunnel on demand.

### Reaching the Task Assessment door from another host

The door binds `ASSESSMENT_HOST` (default `127.0.0.1`) on `ASSESSMENT_PORT` (default `4100`), both read from
`hooks.env`; the unit's `ExecStart` carries no address. To admit one other host, set in `hooks.env`:

```
ASSESSMENT_HOST=0.0.0.0
ASSESSMENT_ALLOW=192.0.2.10
```

`ASSESSMENT_ALLOW` is a comma list of IPs/CIDRs admitted besides loopback, which is always admitted. A source not on
the list gets 403 before the body is read. With a wider bind and no list only loopback is admitted; an entry that does
not parse stops the start (fail closed). A firewall rule for the port is still good practice: the list is checked by
the process, a firewall also keeps strangers from reaching it at all. Restart the unit after a change.

## Settings, and which file wins

| file | holds | owner |
|---|---|---|
| `/etc/litellm/.env` | keys and tokens (mode 0600): provider keys, `LITELLM_MASTER_KEY`, `DATABASE_URL` | you |
| `/etc/litellm/providers.yaml` | decisions: enabled providers, paid on or off, lane floors, capacities, denies with a reason | you; the watchdogs add dated `deny`/`paused` entries ([docs/policy.md](docs/policy.md)) |
| `/etc/litellm/hooks.env` | non-secret answers to what the gateway leaves to you: `FREE_LLM_NOTIFY`, `FREE_LLM_NOTICES`, `FREE_LLM_CONTEXT_METER`, `SK_MCP_URL`, `AGENT_CALLERS`, `SERVICE_CALLERS`, `CLIENT_CALLERS`, `LEAD_CALLERS`, `LAST_CHANCE_CALLERS` | you |
| `/etc/litellm/providers-registry.json` | what is true of each provider (endpoint, key variable, class, limits, how its quota is read) | this repository |
| `/etc/litellm/providers-registry.local.json` | providers this host adds to the registry, laid over it by id; install never writes it | you |

A tool reads a setting through `lib/env.py`: the process environment first, then `hooks.env`, then its own
default — so a command run by hand sees what the unit saw. Every core unit loads `hooks.env` with
`EnvironmentFile=-`, and a bash tool may `source` it. An empty value is an unset one (`first_set` in `lib/env.py`): `NAME=` in the
environment or in `hooks.env` falls through to the next source and the default, so a line left blank in the seeded file means "not set".
To silence the hook for one call name one that keeps the notice and does nothing: `FREE_LLM_NOTIFY=/bin/true model-guard --dry-run`.

### Telling yourself something

The gateway never messages anybody. A tool with something to say calls `lib/notify.py`, which runs the command
named by `FREE_LLM_NOTIFY` as

```
$FREE_LLM_NOTIFY --quiet --source NAME [--urgent] [--severity S] [--kind K] [--category C] [--markdown] [--no-hold] TEXT
```

and expects exit 0 when it kept the notice (an option it does not know may be ignored). With nothing named, each
notice is appended as one JSON line to `/var/lib/free-llm/notices.jsonl`; a hook that is missing, not
executable, slow or failing is recorded the same way with the reason. To check delivery:

```bash
python3 /usr/local/lib/free-llm/notify.py --source core-test "hook test"
```

## What the run looks like

Quoted from a real run, because a transcript edited to match a claim is not evidence. It predates the manifest,
so the two blocks that changed are replaced by what the current installer prints for them (checked with
`install.sh --destdir`); the rest is as recorded. The model names are that day's measurements.

```
== packages
   installed: python3 python3-pip python3-venv python3-yaml curl jq openssl
   installing litellm (this is the slow part)

== the tools
   laid: tool 50, module 27, lib 9, unit 41, data 3, seed 2; 0 host file(s) kept
   launcher installed: /usr/local/bin/model-plan

== the schedule
   8 timers and 2 services will be enabled once the gateway answers

== a provider key
   a master key was generated; it stays in /etc/litellm/.env and never leaves this host
   NVIDIA_NIM_API_KEY taken from the environment

== the catalogue
   Wrote: /etc/litellm/model-catalog.json

== the routes
   nothing measured yet - writing a starter config from what the providers claim
     reasoning  deepseek-ai/deepseek-v4-pro-0813
     code       moonshotai/kimi-k3
     review     nvidia/nemotron-3.5-lightning-30b-a3b
     plan       deepseek-ai/deepseek-v4-flash-0731
     fast       nvidia/nemotron-3-ultra-550b-a55b
     bulk       minimaxai/minimax-m3
     strip_thinking is wired: the heads reason out loud and it takes that out of the answer
     wrote /etc/litellm/config.yaml: 18 entries, 6 lanes with fallbacks

== starting it
   health/readiness: 200

== answering as both an OpenAI and an Anthropic endpoint
   GET  /v1/models    -> 200
   POST /v1/messages  -> 200
```

Two things in that output are worth understanding.

**"nothing measured yet".** `model-plan` sorts models by rating, measured latency and tool-call rate — and on
a new host all three are unknown, so it reports "0 models pass the conditions" and refuses to write. That is
correct: a planner with no data must not overwrite a working config. `model-bootstrap` fills the gap by
choosing from what each provider **claims** about its models, and says so in a comment at the top of the
config. Within the hour `model-guard` has measured the lanes and `model-plan` takes over, and each time it
writes the config it lists the proxy callbacks that config needs.

**The lanes are names, not models.** `code`, `review`, `reasoning`, `plan`, `fast`, `bulk` — what sits behind
each one changes as measurements arrive. Plus one alias worth knowing:

```
lane   ->  whatever the guard last measured as working, and never a model that abandons tasks
```

## Then, from any agent

```bash
export ANTHROPIC_BASE_URL=http://<this host>:4000
export ANTHROPIC_AUTH_TOKEN=<key>
export ANTHROPIC_MODEL=lane
claude
```

Verified on the same run, all three names resolving through the Anthropic endpoint:

```
lane               -> resolved (429: the free daily allowance was spent at the time)
code               -> 200  nvidia_nim/nvidia/nemotron-3.5-lightning-30b-a3b   text: ready
claude-sonnet-5    -> resolved (429, same reason)
```

`429` there is the provider's daily limit, not a fault: the answer arrives once it resets, and
`model-guard` records the lanes as on limit until then rather than pretending otherwise.

OpenAI-protocol clients (opencode, Codex, Cline, Continue) use the same host with
`OPENAI_BASE_URL=http://<host>:4000/v1`. See [SETUP-PC.md](SETUP-PC.md) for the workstation side, including
`llm-claude` and `llm-opencode`, which read a small `client.env` so nothing has to be typed.

## The spend log, and why you may want it

`--with-db` installs Postgres and points LiteLLM at it. It costs a few minutes and about 200 MB, and it buys:

* **per-agent keys** — `workstation-key` issues one restricted to the free lanes, with its own rate limit and
  budget, revocable. Virtual keys are rows in that database; without it the master key is the only key, and
  it opens everything, so it must not travel to a laptop.
* **the watchdogs that read history** — `model-refusals` (deny what refuses our request size),
  `model-daily-cap` (allowances), `model-usage-json` (the dashboard's numbers) and the guard's
  traffic-first check all read the spend log. Without it they degrade to probing rather than reading.

Without the database the gateway still routes, falls back, and is measured by `model-guard`. You lose the
memory, not the routing.

## What runs on a schedule

The manifest turns on 8 timers and 2 services; the table with what each may change is
[docs/watchdogs.md](docs/watchdogs.md). In short:

```
model-policy                                   one loop, every 5 min, for the policy writers below: one write, one plan
  model-guard, model-guard-sweep               measure the lanes with a real request; model-repair re-plans a dead head
  model-refusals, model-daily-cap              deny what refuses, park what is spent
  litellm-unpin, model-deny-recheck            lift expired pins, re-test denies
  quota-watch, quota-replan                    read every allowance (5 min); re-plan when a reset has passed
  last-chance-scrub                            keep the last-chance rung clean
model-health                                   rest what breaks
model-widen, model-prune, model-autoroute-*    widen the chains, drop what was removed, refresh the evidence the planner ranks on
model-watch                                    report
litellm-reload-recheck                         release a held restart
litellm-memory-watch, litellm-engine-watch     services: reload before the kernel does; photograph a growing engine
```

`systemctl list-timers` shows what is next. Left off, laid down for you: **`measured-rating.timer`** (hourly; see
README, starts in shadow — `systemctl enable --now measured-rating.timer` when you want it) and
**`ollama-watchdog`** (only if you run a local Ollama as the floor).

One setting the installer cannot guess: `litellm-memory-watch` compares the proxy's memory with the unit's
`MemoryMax`, and with none set it measures nothing and does nothing. Give it one with
`systemctl edit litellm` (`[Service]` / `MemoryMax=<what this host can spare>`), restart the proxy, and it
reloads the proxy, drained, when it reaches 70% of that.

## When it does not work

```bash
journalctl -u litellm -n 40              # the proxy
model-bootstrap --show                   # what a starter config would contain, and why it is empty
provider-audit                           # is each provider configured, does its endpoint answer
provider-discover --all                  # what each provider we hold a key for actually serves
model-guard --dry-run                    # measure the lanes, change nothing
model-plan --check                       # would every lane have a head
```

Three failures worth naming, because they look like bugs and are not:

* **`Invalid model`** — the config has no such lane. `model-bootstrap --force` rewrites a starter config.
* **`429`** — a daily allowance is spent. `guard.json` carries `paused_until` with the reset time; the lanes
  resume by themselves.
* **an answer full of the model's reasoning** — `strip_thinking.py` must be in `/etc/litellm` and wired as a
  callback. The installer puts it there; `model-bootstrap` says whether it found it.

## Upgrading, and running it twice

Run it again. That is the whole answer, and it is the first thing anybody does after a failure, so it is
tested rather than promised: `tests/smoke-install.sh` installs twice into a temporary root, checks that every
row of the manifest landed with its mode and its bytes, and that a `seed` the host had changed was not
overwritten. On a real host the second run, measured 2026-09-08, differs from the first only by the timer
timestamps and one extra line:

```
== looking at what is already installed
   policy: /etc/litellm/providers.yaml exists and will be kept
   keys: /etc/litellm/.env exists and will be kept
   the service is running; it will be restarted at the end
...
== answering as both an OpenAI and an Anthropic endpoint
   GET  /v1/models    -> 200
   POST /v1/messages  -> 200
```

The routing block is **absent** on the second run: `config.yaml` is written once, from what the providers
claim, and after that it belongs to `model-plan` and the measurements. The first run wrote it like this:

```
== the routes
   nothing measured yet - writing a starter config from what the providers claim
     0 claim tools and a 32k window; using 7 of them
     reasoning  openai/gpt-oss-120b        the hard turn: a plan, a design decision, a long diff
     code       openai/gpt-oss-20b         ordinary agent work, the default
     review     groq/compound-mini         reading a change and judging it
     plan       groq/compound              planning and short reasoning
     fast       openai/gpt-oss-safeguard-20b   titles, summaries, one-liners
     bulk       qwen/qwen3.6-27b           mass, unattended, tolerant of a bad answer
     wrote /etc/litellm/config.yaml: 18 entries, 6 lanes with fallbacks
```

That is one provider's key (Groq, in this run) turned into six working lanes with fallbacks, before anything
has been measured at all. `0 claim tools and a 32k window` is not a mistake: Groq's listing says nothing
about either, so the bootstrap falls back to using them anyway and lets `model-guard` find out - which it
does within the hour.

`install.sh` keeps an existing `.env`, an existing policy, an existing `hooks.env` and an existing config, and
says what it kept. It replaces the tools, the modules, the registry and the units: they are the code.


# Встановлення шлюзу на чистому хосту

Усе нижче — з реального прогону: свіжий контейнер Debian 13, 3 ГБ пам'яті, два ядра, один ключ NVIDIA NIM.
Від створення контейнера до відповідального ендпоінта — близько семи хвилин, з яких більшість це встановлення
LiteLLM.

**Потрібно:** Debian 12/13 або Ubuntu 22.04+, root, ~2 ГБ пам'яті, **один** ключ провайдера з безкоштовним
тарифом (NVIDIA NIM, OpenRouter, Google AI Studio, Mistral, Groq, Cerebras, SambaNova) і вихідний HTTPS.
Всередину нічого стукати не мусить.

```bash
git clone https://github.com/<you>/free-llm.git && cd free-llm
bash install.sh                                    # запитає, чий ключ у тебе є
NVIDIA_NIM_API_KEY=nvapi-… bash install.sh --unattended   # для CI
```

**Дві речі з виводу варто розуміти.** «Нічого ще не заміряно»: `model-plan` сортує моделі за рейтингом,
заміряною латентністю й часткою викликів інструментів — на новому хосту всі три невідомі, тому він каже
«0 моделей проходять умови» і **відмовляється писати**. Це правильно: планувальник без даних не має права
перезаписувати робочий конфіг. Замість нього `model-bootstrap` пише стартовий конфіг із того, що провайдери
**заявляють** про свої моделі, і так і пише це коментарем. За годину `model-guard` заміряє смуги, і далі
керує планувальник.

**Смуги — це назви, а не моделі.** `code`, `review`, `reasoning`, `plan`, `fast`, `bulk`; що за ними стоїть,
змінюється з замірами. Плюс `lane` — псевдонім, який вартовий сам переставляє на робочу смугу й ніколи на
модель, що кидає задачі.

Далі з будь-якого агента:

```bash
export ANTHROPIC_BASE_URL=http://<хост>:4000
export ANTHROPIC_AUTH_TOKEN=<ключ>
export ANTHROPIC_MODEL=lane
claude
```

**Про `--with-db`.** Спенд-лог у Postgres коштує кілька хвилин і ~200 МБ, а дає: **окремі ключі для агентів**
(`workstation-key` — лише безкоштовні смуги, власна стеля, відкликається; без БД єдиний ключ це мастер-ключ, а
він відкриває все й на ноутбук не їде) і **вартових, які читають історію** (`model-refusals`,
`model-daily-cap`, `model-usage-json` і перевірка вартового «спершу трафік»). Без БД шлюз усе одно
маршрутизує й міряється — втрачається пам'ять, не маршрутизація.
