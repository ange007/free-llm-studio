# Installing the gateway on a clean host

Everything below is quoted from a real run: a fresh Debian 13 container, 3 GB of RAM, two cores, one NVIDIA
NIM key, nothing else. From `pct create` to an answering endpoint took about seven minutes, most of it
installing LiteLLM. The latest run from nothing, on 2026-09-22 with 2 GB of RAM, `--with-db` and one Groq key,
took **about three minutes**. It found eight faults on the way, all fixed in the installer; see
[From nothing, measured 2026-09-22](#from-nothing-measured-2026-09-22).

## What you need

* Debian 12/13 or Ubuntu 22.04+, root, ~2 GB of RAM, ~4 GB of disk;
* **one** provider key. Any of these has a free tier: NVIDIA NIM (the widest catalogue), OpenRouter, Google
  AI Studio, Mistral, Groq, Cerebras, SambaNova. More can be added later from the panel or with
  `provider-discover`;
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

Useful flags: `--with-db` adds Postgres and the spend log (see below), `--prefix` moves the tools,
`--no-db` is the default.

## What the run looks like

```
== packages
   installed: python3 python3-pip python3-venv python3-yaml curl jq openssl
   installing litellm (this is the slow part)

== the tools
   45 tools into /usr/local/bin
   strip_thinking.py into /etc/litellm
   policy from providers.example.yaml

== the schedule
   10 timers available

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
   health/readiness: 200 after 12s

== answering as both an OpenAI and an Anthropic endpoint
   GET  /v1/models            -> 200
   POST /v1/chat/completions -> 200  via lane, replied 'Ready.'
   POST /v1/messages         -> 200  via lane, replied 'Ready.'
```

(The last block is from the 2026-09-22 run. Before that date, the OpenAI side was checked only with
`GET /v1/models`, which answers 200 from the config alone without asking any provider.)

Two things in that output are worth understanding.

**"nothing measured yet".** `model-plan` sorts models by rating, measured latency and tool-call rate — and on
a new host all three are unknown, so it reports "0 models pass the conditions" and refuses to write. That is
correct: a planner with no data must not overwrite a working config. `model-bootstrap` fills the gap by
choosing from what each provider **claims** about its models, and says so in a comment at the top of the
config. Within the hour `model-guard` has measured the lanes and `model-plan` takes over.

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

```
model-guard.timer           every 45 min   one lane, asked a real question with tools
model-guard-sweep.timer     04:55          all four lanes at full size
model-refusals.timer        every 10 min   deny what refuses our request size, lift it when it answers
model-repair.timer          every 2 h      probe the tiers, repair what is dead
model-daily-cap.timer       every 30 min   daily allowances into denies, cleared next day
model-widen.timer           03:20          widen the chains with what passes a call check
model-prune.timer           10:20          remove what the providers have removed
model-autoroute-check       04:40          what the router would change (weekly `--apply`)
model-watch.timer           09:25          does each tier still answer with its own primary
litellm-unpin.timer         04:20          lift expired pins
quota-watch                                every provider's allowance, one file
```

`systemctl list-timers 'model-*'` shows what is next.

## When it does not work

```bash
journalctl -u litellm -n 40              # the proxy
model-bootstrap --show                   # what a starter config would contain, and why it is empty
provider-audit                           # is each provider configured, does its endpoint answer
provider-discover --all                  # what each provider we hold a key for actually serves
model-guard --dry-run                    # measure the lanes, change nothing
```

Three failures worth naming, because they look like bugs and are not:

* **`Invalid model`** — the config has no such lane. `model-bootstrap --force` rewrites a starter config.
* **`429`** — a daily allowance is spent. `guard.json` carries `paused_until` with the reset time; the lanes
  resume by themselves.
* **an answer full of the model's reasoning** — `strip_thinking.py` must be in `/etc/litellm` and wired as a
  callback. The installer puts it there; `model-bootstrap` says whether it found it.

## From nothing, measured 2026-09-22

This run re-proves the claim above: from nothing to a working gateway, `--with-db` included. The box was
a new container, 2 cores, 2048 MB of RAM, 512 MB of swap, a 16 GB disk and Debian 13. It held one free-tier
key and ran litellm 1.102.0.

**Getting a clean box: one way, Proxmox only.** Any fresh Debian 12/13 or Ubuntu 22.04+ machine, VM or
container with root does the same job, and nothing after this block depends on Proxmox:

```bash
# Proxmox host only - skip this on anything else
pct create 111 local:vztmpl/debian-13-standard_13.1-2_amd64.tar.zst --hostname gateway-next \
    --unprivileged 1 --features nesting=1 --cores 2 --memory 2048 --swap 512 \
    --rootfs local-lvm:16 --net0 name=eth0,bridge=vmbr0,ip=dhcp --onboot 0
pct start 111
```

On the box itself (the same everywhere):

```bash
GROQ_API_KEY=gsk_… bash install.sh --unattended --with-db
```

| what                                        | measured                                         |
|---------------------------------------------|--------------------------------------------------|
| `pct create` to an IP                       | 16 s                                             |
| first `install.sh`, from nothing            | 150 s, exit 0                                    |
| `pct create` to an answering endpoint       | ~2.5 min (143 s to "Application startup complete") |
| LiteLLM boot with the spend log             | 12 s                                             |
| prisma generate + `migrate deploy` (171)    | ~48 s, inside the first run                      |
| second and third run                        | 61 s and 66 s, exit 0, nothing changed           |

Proof that the second and third runs change nothing: a checksum of every file the installer owns
(`.env`, policy, config, registry, both hooks, all 27 units, the 74 tools), plus the enabled timers, the
migration ledger (171 rows) and the virtual keys (one, `workstation`), taken before and after the run.
`diff` printed nothing. (`model-catalog.json` is left out of that on purpose: every run re-reads the
providers into it, which is the point of running it.) The run found litellm and did not reinstall it, found the database
(`No pending migrations to apply`), kept the key and the config, and `workstation-key` answered
`a key aliased workstation already exists` instead of minting a second one.

Both protocols, asked with the box's own master key right after the third run:

```
/v1/chat/completions model=lane -> 200 0.48s 'ready' type=chat.completion   x-litellm-model-api-base: https://api.groq.com/openai/v1
/v1/messages         model=lane -> 200 0.87s 'ready' type=message
/v1/chat/completions model=code -> 200 0.17s 'ready' type=chat.completion
/v1/messages         model=code -> 200 0.18s 'ready' type=message
lane -> reasoning -> groq/openai/gpt-oss-120b;  callbacks: strip_thinking.handler, rpm_gate.handler
```

### What broke, verbatim, and what changed

The first attempt used a NIM key and the installer as it stood that morning. Every fault below is fixed
in `install.sh` or in `model-bootstrap`, and the timings above come from the fixed installer on a newly
rebuilt container.

1. **`[!!] the gateway did not come up. journalctl -u litellm -n 40`** after `health/readiness: 000`.
   The installer created the schema with `prisma db push`, which leaves tables but no migration ledger.
   LiteLLM's own `migrate deploy` on boot then failed with P3005, baselined the database, and marked all
   172 of its migrations applied, one prisma process each (`Resolving migration: …` every ~2.5 s). The
   boot took **497 s**; the installer waited 30. *Fix:* the installer runs `prisma migrate deploy`
   against LiteLLM's own migrations (`litellm_proxy_extras`) into the empty database, so the boot finds
   `No pending migrations` and answers in 12 s. A database an older installer pushed is still accepted,
   with a note that the first boot will take minutes. The readiness wait is now up to 10 minutes while
   the unit is alive, printing the journal's last line every minute.
2. **`rpm_gate.py is not in /etc/litellm - a lane with no rpm budget waits a bounded moment instead of
   refusing will not happen`**. `model-bootstrap` wires two callbacks, and the installer copied only
   `strip_thinking.py`. *Fix:* both are installed.
3. **`litellm: `** with no version. `litellm --version` prints a blank line first. *Fix:* the first
   non-empty line is printed.
4. **Step 7 sat for four minutes printing nothing** on `POST /v1/messages`. That day NIM's free tier took
   45 s to over 60 s for a 20-token answer when asked directly, and the installer's curl had no timeout.
   *Fix:* every check is bounded at 90 s. The OpenAI side is now a real `POST /v1/chat/completions`
   instead of `GET /v1/models`. The master key reaches curl through a mode-600 header file instead of
   argv, where `ps` had shown it.
5. **The six starter lanes were speech-to-text models**, e.g.
   `code  groq  whisper-large-v3-turbo  ordinary agent work, the default`, with `allam-2-7b` (a 4k window)
   as the rest. `model-catalog` had read Groq's 11 models, and then `provider-discover --all --write`
   *replaced* the basket with 3: `groq  8 of its models need paid requests - not enrolled (3 of 11 are
   reachable without paid requests)`. Groq's listing now carries its paid-tier list price, but the free
   key answers those models (`openai/gpt-oss-120b -> 200 0.46 s`). *Fix:* the installer uses
   `--merge`, as `model-refresh` already does on its timer, and `model-bootstrap` never puts a
   whisper/orpheus/tts/prompt-guard/embedding model in a chat lane. The same price filter is still
   reached from the panel through `provider-apply`; that is filed as
   `docs/TASKS/proposed/rig-model-2026-09-22-discovery-calls-groqs-free-models-paid-and-provider-apply-writes-that.md`.
6. **`replied an empty text`** on both protocols. At `max_tokens: 20` the gpt-oss heads spend every
   token reasoning, and `strip_thinking` removes it. *Fix:* the check asks for 200 tokens and quotes the
   reply.
7. **The second run reinstalled LiteLLM.** Under `pct exec` (as under cron or a bare unit) the PATH is
   `/sbin:/bin:/usr/sbin:/usr/bin`, so step 1 did not see `/usr/local/bin/litellm`. *Fix:* the installer
   puts `$PREFIX/bin` and `~/.local/bin` on its own PATH.
8. **"the service is running; it will be restarted at the end" was not true** without `--with-db`:
   `systemctl enable --now` leaves a running unit alone. *Fix:* `enable` + `restart`.

Not proven by this run: a `--no-db` install (not re-run after these fixes), the interactive key menu,
Ubuntu, and any provider other than Groq end to end. The live gateway also wires a third callback,
`cooldown_bound`, which reached this repository (`1b6efc9` (archive: «fix: a provider's cooldown is bounded, seen, and its quota withdrawn…»)) while this run was going on. Neither
`install.sh` nor `model-bootstrap` installs or wires it yet, so a fresh gateway runs without it (filed as
`docs/TASKS/proposed/rig-model-2026-09-22-a-fresh-gateway-gets-two-of-the-three-callbacks.md`).

## Upgrading, and running it twice

Run it again. That is the whole answer, and it is the first thing anybody does after a failure, so it is
tested rather than promised. The second run on the same host, measured 2026-09-08 - the only differences
from the first are the timer timestamps and one extra line:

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


`install.sh` is idempotent: it keeps an existing `.env`, an existing policy and an existing config, and says
what it kept. Re-running after a failure is the intended way to continue.

---

# Встановлення шлюзу на чистому хосту

Усе нижче — з реального прогону: свіжий контейнер Debian 13, 3 ГБ пам'яті, два ядра, один ключ NVIDIA NIM.
Від створення контейнера до відповідального ендпоінта — близько семи хвилин, з яких більшість це встановлення
LiteLLM. Прогін 2026-09-22 з нуля (2 ГБ, `--with-db`, один ключ Groq) — близько трьох хвилин, повторні прогони
нічого не змінюють; вісім знайдених і виправлених збоїв описано англійською в розділі
[From nothing, measured 2026-09-22](#from-nothing-measured-2026-09-22). Команди `pct` там — лише один зі
способів отримати чистий Debian, не обов'язкова частина.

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
