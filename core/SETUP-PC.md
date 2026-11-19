# Coding agents on a workstation, through the gateway

The gateway answers **both** protocols on one port, so a coding agent on a laptop gets the same measured
routing and the same daily-allowance guards as anything else pointed at it - with nothing installed
locally.

Throughout this file `<gateway>` is the host running the gateway and `4000` its port. Both are
configuration: `LITELLM_HOST` and `LITELLM_PORT` in the `client.env` the installer writes, or the two
environment variables below if you set them by hand.

| what the client speaks | endpoint | how it authenticates |
|---|---|---|
| Anthropic (Claude Code, Claude-compatible clients) | `http://<gateway>:4000/v1/messages` | `x-api-key` or `ANTHROPIC_AUTH_TOKEN` |
| OpenAI (opencode, Codex, Cline, Continue, Aider, Zed) | `http://<gateway>:4000/v1` | `Authorization: Bearer …` |

Measured on 2026-09-08 from a different host, with a workstation key:

```
anthropic 200  {"type":"message","role":"assistant","model":"claude-sonnet-5", …}
openai    200  models visible to the key: 15
plan-paid 403  key not allowed to access model
```

## 1. Get a key. Not the master key.

The master key opens every route, including the paid ones, and has no ceiling; it stays on the gateway host.
A workstation gets its own key - free lanes only, 60 requests a minute, a 2 USD/30 d tripwire (free models
bill zero, so any movement means something is routing to a paid model and the key stops instead of the bill
growing):

```bash
# on the gateway host
workstation-key                  # prints the key once; re-run to see what that key may do
workstation-key --name laptop    # one key per machine, so one can be revoked without the others
workstation-key --refresh        # bring an issued key's model list up to date, secret unchanged
```

### A paid client key

A `-paid` lane (policy `paid_variants: [code, review]`) is callable only by one dedicated key, and that key cannot be minted without a budget:

```bash
# on the gateway host
workstation-key --paid --budget 20 --budget-duration 30d   # alias PAID_CLIENT_ALIAS (default client-paid); free lanes + the -paid variants
workstation-key --paid --budget 20 --refresh               # bring its model list and budget up to date, secret unchanged
workstation-key --paid --revoke                            # delete it
```

`PAID_CLIENT_BUDGET` / `PAID_CLIENT_BUDGET_DURATION` in `hooks.env` stand in for the flags. Every other key, the master key included, gets a 403 on a `-paid` lane
(`paid_variant_gate`; refusals in `/var/lib/litellm/paid-variant-refusals.jsonl`).

`--refresh` is not a formality. The key on this workstation was issued before the `lane` alias existed, so
it could not reach the one model name every launcher asks for:

```
  [!!] the key cannot reach: lane, agent
       `workstation-key --refresh` brings it up to date without changing the secret
```

Keep it in your own password store. It is not in this repository and must not be - this file is published.

### On Windows, one command instead of four variables

```powershell
.\install.ps1 -Url http://<gateway>:4000 -Key sk-...
```

It proves the gateway **before** writing anything - an installer that leaves a working-looking config
pointing at a dead gateway turns into an authentication error inside an agent, which sends the reader
looking in the wrong place. The real run, on 2026-09-08:

```
  gateway   http://<gateway>:4000  (health: 200)
  lane      answered (answered as lane)
  config    C:\Users\<you>\.config\free-llm\client.env (written)
  launcher  C:\Users\<you>\AppData\Local\free-llm\bin\llm-agent.ps1 (written)
  launcher  llm-claude.cmd (written)
  launcher  llm-opencode.cmd (written)
  launcher  llm-codex.cmd (written)
  PATH      C:\Users\<you>\AppData\Local\free-llm\bin added for this user
```

Run it again and it changes nothing, which is what an installer must do because re-running is the first
thing anybody does after a failure:

```
  config    ...\client.env (unchanged)
  launcher  ...\llm-agent.ps1 (unchanged)
  launcher  llm-claude.cmd (unchanged)
  PATH      ...\free-llm\bin already there
```

Then, in a new terminal:

```
> llm-claude --show
  config    C:\Users\<you>\.config\free-llm\client.env
  gateway   http://<gateway>:4000  (health: 200)
  lane      lane   small: fast
  command   claude
  key       sk-… (25 characters, not printed)

> llm-claude                 # Claude Code against the gateway, on the `lane` alias
> llm-opencode               # opencode, same key, OpenAI protocol (adds --model lane itself)
> llm-codex                  # Codex, same key
> llm-claude --lane code     # pin one session to a lane by hand
```

### Pick one provider's model by name

A lane chooses for you. To work with one model of one provider, name it: `<account>:<model>`, lower case, one name per free deployment
(`hetzner:qwen3.8-27b`, `nim:qwen/qwen3.8-27b`; two accounts serving the same upstream id are two names). The account is the provider's
allowance name, the model is the id without its route prefix. `workstation-key --refresh` on the gateway host grants every such name to the key
(free deployments only; a paid or subscription deployment has no name and cannot be granted), and `GET /v1/models` with that key lists them.

```bash
export ANTHROPIC_MODEL=hetzner:qwen3.8-27b        # Claude Code on that one deployment
opencode --model hetzner:qwen3.8-27b              # opencode and any OpenAI-protocol client: the same string as the model
```

A name goes to that deployment only: no fallback, no lane chain. When the account is held (its pace, a 429 hold, a spent budget) the answer is a 429 with
`Retry-After`, never another model - choose another name, or `lane`, to carry on.

That is configuration. The proof that it *routes* is an agent that starts and answers with nothing typed -
measured 2026-09-08 on this workstation:

```
> llm-claude -p "reply with the single word ready" --max-turns 4 --output-format json
{"type":"result","subtype":"success","is_error":false,"num_turns":3,"result":"ready",
 "duration_ms":62729,"total_cost_usd":0.137313,
 "modelUsage":{"lane":{"inputTokens":44421,"outputTokens":270,"contextWindow":200000}}}
```

**Ignore `total_cost_usd`.** It is the client's own estimate against Anthropic's price list for a model that
was never called. The gateway's answer for the same session, from the key itself:

```
> workstation-key --name pc
  alias     pc
  rpm       60 | budget 2.0 USD / 30d | spent 0.0
```

`spent 0.0` is the real number: a free lane bills zero, which is the whole point. The 2 USD budget is a
tripwire - if it ever moves, something is routing to a paid model and the key stops instead of the bill
growing.

Sixty-two seconds for one word is also real, and normal for a free reasoning head: it thinks out loud first.
If that matters for a particular task, `--lane fast` picks the quick lane for one session.

If you write your own PowerShell wrapper, know this one: do **not** declare parameters for the arguments you
pass through. A `[Parameter()]` attribute turns the script into an advanced function, which brings
PowerShell's common parameters with it - and `-p` then uniquely prefix-matches `-PipelineVariable` and
swallows the next token. `llm-claude -p "..."` reached Claude Code as a bare `--print` with no prompt until
the launcher was changed to read `$args` and take the agent name from an environment variable.

The key lives in `client.env` and nowhere else: not in the environment of your shell, not in its history.
The file's ACL is broken from inheritance and granted to your account only - the equivalent of `chmod 600`:

```
> icacls %USERPROFILE%\.config\free-llm\client.env
  ...\client.env DESKTOP\you:(R,W)
  Successfully processed 1 files; Failed processing 0 files
```

The same three launchers exist for Unix (`llm-claude`, `llm-opencode`, `llm-codex` - symlinks to
`llm-agent`) and read the same path, so a machine with both Git Bash and PowerShell has one configuration
rather than two that drift.

The gateway itself is **not** installed on Windows and should not be: we have never measured LiteLLM there.
`install.ps1` is the client half only.

## 2. Claude Code

Claude Code reads the base URL, the token, and which model to use for the main and the small-fast slot:

```bash
# bash / zsh
export ANTHROPIC_BASE_URL=http://<gateway>:4000
export ANTHROPIC_AUTH_TOKEN=sk-…            # the workstation key
export ANTHROPIC_MODEL=lane                # follows the guard: always the lane measured to work
export ANTHROPIC_SMALL_FAST_MODEL=fast      # titles, summaries, cheap turns
claude
```

```powershell
# PowerShell
$env:ANTHROPIC_BASE_URL = "http://<gateway>:4000"
$env:ANTHROPIC_AUTH_TOKEN = "sk-…"
$env:ANTHROPIC_MODEL = "lane"
$env:ANTHROPIC_SMALL_FAST_MODEL = "fast"
claude
```

## 3. OpenAI-protocol clients

```bash
export OPENAI_BASE_URL=http://<gateway>:4000/v1
export OPENAI_API_KEY=sk-…
# opencode
opencode --model lane
# Codex / Cline / Continue: set the base URL and key in their own settings, then pick `code` as the model
```

**opencode (CLI and Desktop app) needs none of that on Windows.** `install.ps1` also writes the gateway into opencode's
global config (`~\.config\opencode\opencode.jsonc`, shared by the CLI and the Desktop app) as the provider `free-llm`
(`@ai-sdk/openai-compatible`, base URL `<gateway>:4000/v1`) with every model name this key can reach, as the
gateway's `/v1/models` lists it (`lane` first; the `claude-*` aliases of the Anthropic front door are left out). opencode
does not read that list itself, so run the installer again after the gateway gains a lane. It sets `model: free-llm/lane` and `small_model: free-llm/fast` unless you
already chose one. It is merged, never overwritten: your other keys stay (a `.bak` of the previous file is kept the first
time it changes, and comments in a JSONC file are not carried over). The key is not in that file: it is a reference,
`{file:~/.config/free-llm/opencode.key}`, to a one-line file next to `client.env` with the same user-only ACL. A file
reference is read by whichever process loads the config, so the Desktop app works from the Start menu; `{env:FREE_LLM_KEY}`
would need a user environment variable that an already-running desktop session does not see, and would hand the key to
every process you start. Run again: `opencode  provider free-llm in ... (unchanged)`. `-SkipOpencode` leaves it alone;
if opencode is not installed the step is skipped. Then `opencode run "say hi"` answers through `free-llm/lane`.

## 4. Which lane to pick

Names are lanes, not models: what sits behind a lane is decided by measurement and changes. `model-guard`
measures each of them with a real request and tools offered, and writes the current answer to
`/etc/litellm/guard.json` on the gateway host - `lanes`, `usable_lanes` and `recommended_lane`, described in
[docs/contract.md](docs/contract.md). `model-guard --dry-run` there prints the same verdicts without
changing anything.

| lane | for | as measured on 2026-09-08 |
|---|---|---|
| `reasoning` | the hard turn: a plan, a design decision, a long diff | nemotron-3-ultra-550b, 9.4 s |
| `code` | ordinary agent work, the default | nemotron-3-ultra-550b, 6.4 s |
| `review` | reading a change and judging it | shares the NIM allowance; 429 under load |
| `fast` | titles, summaries, one-liners | the cheap quick lane |
| `plan` | **not for long agent loops** | codestral-2508: answers in 1.5 s and abandons a task in minutes |
| `bulk` | mass, unattended, tolerant of a bad answer | measured at 0 tool calls out of 3 |

`plan` and `bulk` are in `agent_unfit` in the policy for the reason written next to them: they answer a probe
perfectly and cannot carry a hundred-step loop.

**Prefer the name `lane`.** It is not a lane - it is an alias `model-guard` re-points at whichever lane it
last measured as working, and never at one in `agent_unfit`. A workstation gets that decision through this
name and needs nothing else; a consumer that wants to make its own choice reads `guard.json` instead.
Typing `code` into a shell profile is how a laptop ends up on a lane the gateway moved off hours ago.

One thing to expect in a reply: the free heads reason out loud, so `content` can begin with a `thinking`
block and carry the answer in the `text` block after it. Claude Code handles that; a `curl` check should read
the text block rather than `content[0]`.

## 5. What you are sharing

The free daily allowances are **the same ones every other client of this gateway uses** - one NIM quota
across every model reached through it, for example. An agent in a tight loop on a laptop is the fastest way
to empty it, which is why the key is capped at 60 requests a minute. If the lanes start answering `429`,
read `/etc/litellm/usage.json` before assuming the gateway is broken: `limits.rows` says what is spent and
`resets_at` says when the provider's own clock rolls over.

## 6. When it does not work

```bash
# is the lane alive at all?
curl -s http://<gateway>:4000/v1/models -H "Authorization: Bearer sk-…" | head -c 200
# does the Anthropic front door answer?
curl -s -X POST http://<gateway>:4000/v1/messages \
  -H "x-api-key: sk-…" -H "anthropic-version: 2023-06-01" -H "Content-Type: application/json" \
  -d '{"model":"lane","max_tokens":25,"messages":[{"role":"user","content":"say ready"}]}'
```

`403 key not allowed to access model` means you named a paid lane. `429` means the allowance is spent -
`guard.json` carries `paused_until` with the reset time. A `200` with text that is not text (`<unk>…`) means
a model has gone bad: that is what `model-guard` watches for, and it will have taken the model out within
the hour.

---

# Агенти на ПК через шлюз

Шлюз відповідає **обома** протоколами на одному порті, тому агент на ноутбуці користується тією самою
маршрутизацією за замірами й тими самими вартовими лімітів, що й будь-який інший клієнт шлюзу, — і локально
ставити нічого не треба. Далі `<gateway>` — хост, на якому стоїть шлюз, `4000` — його порт; обидва є
конфігурацією (`LITELLM_HOST`, `LITELLM_PORT`).

**Ключ.** Мастер-ключ відкриває все, включно з платним, і не має стелі — він лишається на хості шлюзу. Для ПК
береться свій: лише безкоштовні смуги, 60 запитів на хвилину, 2 USD/30 днів як сигналізація (безкоштовні
моделі коштують нуль, тож будь-який рух означає, що щось пішло на платну модель — і ключ стане, а не рахунок
виросте). Видається командою `python3 /usr/local/bin/workstation-key` на хосту шлюзу. У репозиторії ключа
немає й бути не може — цей файл публікується.

**Claude Code:**

```powershell
$env:ANTHROPIC_BASE_URL = "http://<gateway>:4000"
$env:ANTHROPIC_AUTH_TOKEN = "sk-…"
$env:ANTHROPIC_MODEL = "lane"
$env:ANTHROPIC_SMALL_FAST_MODEL = "fast"
claude
```

**Клієнти протоколу OpenAI** (opencode, Codex, Cline, Continue): `OPENAI_BASE_URL=http://<gateway>:4000/v1`
і той самий ключ.

**opencode (CLI і Desktop) на Windows нічого з цього не потребує.** `install.ps1` дописує шлюз у глобальний конфіг
opencode (`~\.config\opencode\opencode.jsonc`, спільний для CLI і Desktop) як провайдера `free-llm`
(`@ai-sdk/openai-compatible`, `<gateway>:4000/v1`) з усіма назвами, до яких ключ має доступ за `/v1/models` шлюзу
(`lane` першою; псевдоніми `claude-*` для Claude Code не пишуться). Сам opencode цей список не читає, тож після нової
ланки на шлюзі запусти інсталятор ще раз. Ставить `model: free-llm/lane`, `small_model: free-llm/fast`, якщо ти не обрав свої. Це злиття,
а не перезапис: інші ключі лишаються (перша зміна залишає `.bak`; коментарі JSONC не переносяться). Ключа в конфігу
немає — лише посилання `{file:~/.config/free-llm/opencode.key}` на однорядковий файл поруч із `client.env` з тим самим
ACL лише для тебе. Файл читає той процес, що завантажує конфіг, тож Desktop працює й зі Start; `{env:FREE_LLM_KEY}`
потребував би змінної середовища, якої вже запущений сеанс не бачить, і роздавав би ключ усім процесам. Повторний
запуск друкує `(unchanged)`. `-SkipOpencode` пропускає крок; якщо opencode не стоїть — крок пропускається.

**Яку смугу брати. Найкраще — `lane`.** Це не смуга, а псевдонім, який `model-guard` сам переставляє на ту
смугу, яку щойно заміряв як робочу, і ніколи — на ту, що в `agent_unfit`. ПК отримує це рішення просто через
цю назву; клієнт, який хоче вирішувати сам, читає `guard.json` (див. [docs/contract.md](docs/contract.md)).
Вписати `code` у профіль оболонки — це рівно те, як ноутбук залишається на смузі, з якої шлюз з'їхав три
години тому.

Смуги напряму: `code` для звичайної роботи, `reasoning` для важкого, `fast` для дрібниць. **`plan` і `bulk`
не бери для довгих агентських циклів** — у політиці вони в `agent_unfit`: відповідають на пробу бездоганно й
кидають задачу за хвилини (codestral: 1.5 с на пробі, три довгі задачі по 4–7 хвилин без жодного записаного
рядка).

І одна очікувана дрібниця у відповіді: безкоштовні моделі думають уголос, тому `content` може починатися
блоком `thinking`, а сама відповідь буде в `text` після нього. Claude Code це розуміє; перевірка через `curl`
має читати саме текстовий блок, а не `content[0]`.

**Що ти ділиш.** Безкоштовні добові норми — ті самі, якими живе кожен інший клієнт цього шлюзу, а в NIM це
одна норма на всі моделі. Агент у щільному циклі вичерпує її найшвидше — тому ключ і обмежений 60 запитами
на хвилину. Якщо смуги почали віддавати `429`, спершу подивись `/etc/litellm/usage.json` (`limits.rows` —
скільки витрачено, `resets_at` — коли скидається за годинником провайдера), а не вважай шлюз зламаним.
