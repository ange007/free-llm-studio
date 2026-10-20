---
id: rig-core-10-installers-and-launchers
project: free-llm
source: decision
severity: major
evidence:
  - "the core build assembles 109 files and 940 KB with no README-core.md and no SETUP-CORE.md - a reader would get the tools and no way in"
  - "free-claude-code ships scripts/install.sh and scripts/install.ps1 plus five launchers (fcc-server, fcc-claude, fcc-codex, fcc-pi, fcc-opencode); its whole first-run experience is one command"
  - "our gateway already answers both protocols (measured 2026-09-08: /v1/messages 200, /v1/models 200, a restricted key 403 on a paid lane) - so the distance to a first-run experience is documentation and two wrappers, not architecture"
  - "SETUP-PC.md exists and needs env variables typed by hand into a shell profile; the alias `lane` was added the same night precisely because a typed value goes stale"
acceptance: "on a clean Debian container, `bash install.sh` produces a gateway answering both protocols and prints the workstation key; `llm-claude` and `llm-opencode` start those agents against it with no environment typed by hand; both proven end to end and quoted in SETUP-CORE.md"
generated_by: decision
state: done
---

# One command in, two commands to use it

The core is ready to be read and not ready to be *started*. What a stranger needs, in order: a page that
says what this is, a command that installs it, and a way to point their agent at it without learning our
variable names. The third one is also what we want ourselves - a typed `ANTHROPIC_MODEL=code` in a shell
profile is how a laptop stays on a lane the rig moved off hours ago.

## What to borrow, and what not

`free-claude-code`'s first-run experience is the one thing it does better than us: `install.sh`,
`install.ps1`, and a launcher per agent. Worth copying in shape - a single command, a printed next step, no
architecture decisions asked of the reader.

Not worth copying: its admin UI (we have a panel), its routing (a static list against our measured one), and
its habit of asking for fifty keys up front. Ours asks for **one** provider and says which others exist.

## The three ways in

1. **A clean host** (`install.sh`): apt, python, the tools into `/usr/local/bin`, the units and timers, a
   `providers.yaml` from the example, one key asked interactively, `model-catalog` then
   `model-plan --apply --write`, then `llm-verify`. Ends by printing the endpoint, the workstation key and
   the two lines to paste into an agent.
2. **Docker compose** (`compose.yaml` in `quickstart/`): the same, for somebody who does not want it on
   their host. The watchdog timers become a small supervisor inside the container.
3. **Already have a gateway** (`SETUP-PC.md`, written): two variables and `lane`.

Every step of the first two is idempotent: re-running must be safe, because the first thing anybody does
after a failure is run it again.

## The launchers

`llm-claude`, `llm-opencode`, `llm-codex` - three lines each: read the endpoint and the key from
`/etc/free-llm/client.env` (or `~/.config/free-llm/client.env`), export `ANTHROPIC_*` or `OPENAI_*`, exec the
agent with `lane` as the model. The value of them is not saving keystrokes; it is that the model name stays
`lane` and follows the guard, and that a key never ends up in shell history.

## Work

1. `README-core.md`: what this is in five lines, the measured numbers that make it worth reading (one
   allowance shared across 81 models is why the routing exists), and the three ways in.
2. `SETUP-CORE.md`: written **from a real run** on a clean container, with its actual output quoted.
3. `install.sh`: interactive, idempotent, `--unattended` for CI, refusing to run as a second copy on a host
   that already has one.
4. `install.ps1`: only the client half - a Windows box points an agent at an existing gateway; nobody should
   run LiteLLM on Windows because we have never measured it there.
5. `llm-claude` / `llm-opencode` / `llm-codex` + `client.env`.
6. The clean-host test: create a container from the Debian 13 template, run `install.sh --unattended` with
   one key, assert both protocols answer, then destroy it. That run is what `SETUP-CORE.md` quotes.

## Acceptance

* a container created from a template and installed with one command answers `/v1/chat/completions` and
  `/v1/messages`;
* `install.sh` run twice changes nothing the second time and says so;
* `llm-claude` starts Claude Code against the gateway with nothing typed, on a machine where only
  `client.env` exists;
* `SETUP-CORE.md` quotes the real output of the real run, not an example;
* `rig/make-core.sh` finishes with "ready: nothing private survived the build".

## Boundary

The installer configures the gateway and nothing else. It does not install the canvas, the panel, the bridge
or any of this rig - that is `SETUP-NEW-RIG.md`, and keeping the two apart is the point of the split.

## Closed 2026-09-08

```
== on a clean Debian 13 container (created, installed, destroyed)
   health/readiness: 200
   GET  /v1/models    -> 200
   POST /v1/messages  -> 200
   the routes: 0 claim tools and a 32k window; using 7 of them
               reasoning openai/gpt-oss-120b | code openai/gpt-oss-20b | review groq/compound-mini
               plan groq/compound | fast openai/gpt-oss-safeguard-20b | bulk qwen/qwen3.6-27b
               wrote /etc/litellm/config.yaml: 18 entries, 6 lanes with fallbacks
== the second run, same host
   policy: /etc/litellm/providers.yaml exists and will be kept
   keys: /etc/litellm/.env exists and will be kept
   (the routing block is absent - config.yaml is written once)
   GET /v1/models -> 200 | POST /v1/messages -> 200
== on Windows, with only client.env
   > llm-claude -p "reply with the single word ready" --max-turns 4 --output-format json
   {"subtype":"success","num_turns":3,"result":"ready","modelUsage":{"lane":{"inputTokens":44421}}}
   > workstation-key --name pc
     rpm 60 | budget 2.0 USD / 30d | spent 0.0        <- the free lane billed nothing
== the build
   files: 101 | tools: 52 | units: 27 | documents: 11
   ready: nothing private survived the build.
```

One thing the installer offers a Windows reader was deliberately left out: it does **not** install the
gateway there, and should not - LiteLLM has never been measured on Windows. `install.ps1` writes
`client.env` with an ACL granted to one account, installs three launchers, and proves the gateway answers
before writing anything.

### What only a clean host could have told us

* **`model-bootstrap` was 0 bytes** in the mirror, and in the Windows copy that syncs with it. The build
  copied the empty file and still reported "ready: nothing private survived the build" - which was true and
  useless. The only intact copy was in a previous build under `/tmp/core-build`. `make-core.sh` now fails
  the pre-publication check on any empty file, and that check was proved by planting one.
* **`install.ps1` carried our gateway address into the build**: the anonymiser's extension list was written
  when everything shippable was `.md`, `.sh` or `.py`. It now covers `.ps1/.psm1/.cmd/.bat`.
* **The workstation key could not reach `lane`.** The alias every launcher sets as the model was created
  after the key was issued, so a fresh `llm-claude` would have failed on its first turn with what looks
  like an authentication error. `workstation-key` also could not find the key it had itself created -
  `/key/list?key_alias=` returns token hashes without `return_full_object=true`, so the tool concluded
  nothing existed and `/key/generate` then refused the duplicate alias with a bare 400. It now pages the
  listing, takes `--name` for one key per machine, and has `--refresh` to bring an issued key's model list
  up to date without changing its secret.
* **`-p "prompt"` never reached the agent** through the first version of the launcher. A `[Parameter()]`
  attribute makes a PowerShell script an advanced function, and `-p` then uniquely prefix-matches the common
  parameter `-PipelineVariable` and swallows the next token. The launcher reads `$args` and takes the agent
  name from an environment variable instead; the trap is written into SETUP-PC.md for anybody wrapping it
  themselves.

### The spend-log path, which is where the key comes from

`--with-db` was broken on a clean host in three ways, each hidden behind the next:

```
Exception: Unable to find Prisma binaries. Please run 'prisma generate' first.
Authentication Error, The table `public.LiteLLM_VerificationToken` does not exist in the current database
Authentication Error, Database not connected          <- the proxy started before DATABASE_URL existed
```

The generator binary (`prisma-client-py`) lives beside the `prisma` CLI in the uv tool environment and is
not on PATH, and `command -v litellm` answers with a symlink in `~/.local/bin` that has neither. So the step
now resolves the symlink, generates the client, pushes the schema, and restarts the proxy before anything
asks it for a key. A failure there disables the spend log and **not** the gateway - a gateway that will not
boot answers nothing, which is the worse outcome by far - and it names the step that failed with the line
from its own log.

The whole acceptance, on a container created for it and destroyed after:

```
== the spend log
   prisma client generated and the schema pushed
== answering as both an OpenAI and an Anthropic endpoint
   GET  /v1/models    -> 200
   POST /v1/messages  -> 200
== a key for your agents
     key: sk-...
     models: 17 free lanes and aliases | rpm 60 | budget 2.0 USD / 30d
-- and that key, from the same host:
   lane               200
   claude-sonnet-5    200
   plan-paid          403 (403 expected)
```

Two more first-run faults the same runs exposed, both now fixed in the core rather than worked around:

* **the core shipped no provider registry.** `provider-discover`, `provider-state` and `provider-audit` -
  two of which the installer recommends by name in its closing lines - had nothing to read on a fresh host.
  The registry is in the manifest now and the installer copies it to `/etc/litellm/providers-registry.json`
  ("49 providers, 14 with a free tier"), which is also where the key menu and the `--unattended` environment
  scan come from instead of a hardcoded seven that never mentioned LLM7.
* **`openai/<model>` 404s on the Anthropic front door under LiteLLM 1.100**, which is what a clean host
  installs today while our own gateway runs 1.79. Measured, four shapes, one LLM7 key:

  ```
  probe-plain (openai/)   /v1/messages 404 upstream_not_found   /v1/chat/completions 200
  probe-openai-like       400 Unmapped LLM provider              400 Unmapped LLM provider
  probe-hosted-vllm       200                                    200
  ```

  1.100 passes an Anthropic request through to `<api_base>/v1/messages`, which no OpenAI-compatible provider
  has. `model-bootstrap` writes `hosted_vllm/` for providers with no native LiteLLM provider; tools survive
  the translation (`content parts: ['text','tool_use']`). **This is a note for the LiteLLM upgrade on our own
  gateway**: every generic provider in its `config.yaml` is written `openai/` and works only because 1.79
  translates it.
