> **Read this as a history, not as an instruction.** This file describes how the rig was assembled,
> including the old OpenHands server (`openhands-app`, port 3000). That was removed on 23 August 2026:
> the container, the unit, the image and the data. The current state is canvas
> (`/opt/stacks/agent-canvas`), with the skills in `/root/.openhands-canvas/skills`, and whatever has
> changed since is recorded in `log.md`.

# Rebuild from scratch

Everything needed to recreate the LLM stack if a host dies. Written from the
working install, not from upstream docs — the gotchas are the point.

Hosts: LXC **104** `openwebui` (192.168.1.162) = LiteLLM + Ollama.
LXC **109** `devtools` (192.168.1.232) = OpenHands + code-server.

---

<!-- toc -->

## Contents

- [Part 1 — LiteLLM proxy (the model gateway)](#part-1-litellm-proxy-the-model-gateway)
- [Part 2 — OpenHands (the agent host)](#part-2-openhands-the-agent-host)
- [Part 3 — code-server (the agent host)](#part-3-code-server-the-agent-host)
- [Reapplying the whole OpenHands configuration](#reapplying-the-whole-openhands-configuration)
- [The Telegram bridge and the services around it](#the-telegram-bridge-and-the-services-around-it)
- [The working directory and the weight of the fixed part of the prompt](#the-working-directory-and-the-weight-of-the-fixed-part-of-the-prompt)
- [The model layer: what, where and why](#the-model-layer-what-where-and-why)
- [The shared-code map](#the-shared-code-map)
- [The planned move of the libraries into `libs/`](#the-planned-move-of-the-libraries-into-libs)
- [Agent Canvas (the agent host)](#agent-canvas-the-agent-host)
- [Telegram: the action trail, `/plan`, `/todo` and the language of answers](#telegram-the-action-trail-plan-todo-and-the-language-of-answers)
- [Telegram: topics, `/sync` without duplicates, and how long the action card lives](#telegram-topics-sync-without-duplicates-and-how-long-the-action-card-lives)
- [The model tier is chosen by the bridge, not by the agent](#the-model-tier-is-chosen-by-the-bridge-not-by-the-agent)
- [One progress card: actions and thoughts together](#one-progress-card-actions-and-thoughts-together)
- [What "stuck" means](#what-stuck-means)
- [Searching in the sandbox: `rg`, never `grep -r`](#searching-in-the-sandbox-rg-never-grep--r)
- [Always-on context: 13.2 → 8.3 KB, and why the suffix almost disappeared](#always-on-context-132-83-kb-and-why-the-suffix-almost-disappeared)
- [Getting out of a loop: two automatic rungs, then the user](#getting-out-of-a-loop-two-automatic-rungs-then-the-user)
- [The progress card carries thoughts too](#the-progress-card-carries-thoughts-too)
- [The anti-loop hint is built from evidence, not from a template](#the-anti-loop-hint-is-built-from-evidence-not-from-a-template)
- [Finishing with open items is not finishing](#finishing-with-open-items-is-not-finishing)
- [Reply buttons: when the question is real](#reply-buttons-when-the-question-is-real)
- [Batching actions: a step costs a whole context](#batching-actions-a-step-costs-a-whole-context)
- [Asking through a tool, not by parsing prose](#asking-through-a-tool-not-by-parsing-prose)
- [Automations: the service is already running, webhooks are not](#automations-the-service-is-already-running-webhooks-are-not)
- [MCP servers removed, and what covers each of them now](#mcp-servers-removed-and-what-covers-each-of-them-now)
- [The date in the context was frozen](#the-date-in-the-context-was-frozen)
- [`run_e2e`: Playwright end-to-end through ServerKit](#run_e2e-playwright-end-to-end-through-serverkit)
- [Conversations created in the GUI take different settings from those created with `/new`](#conversations-created-in-the-gui-take-different-settings-from-those-created-with-new)
- [Binding a project automatically from the task text](#binding-a-project-automatically-from-the-task-text)
- [Two gaps in tier selection](#two-gaps-in-tier-selection)
- [The tier ladder: driven by the bridge, visible in both UIs](#the-tier-ladder-driven-by-the-bridge-visible-in-both-uis)
- [Injections from the bridge: one at a time](#injections-from-the-bridge-one-at-a-time)
- [Invalid tool calls mean a weak model, not bad wording](#invalid-tool-calls-mean-a-weak-model-not-bad-wording)
- [Where the rules actually live (measured)](#where-the-rules-actually-live-measured)
- [Language per channel, and why there were no buttons (measured)](#language-per-channel-and-why-there-were-no-buttons-measured)
- [The bridge's hints are spent per model, not per conversation](#the-bridges-hints-are-spent-per-model-not-per-conversation)
- [Deploying from nothing: `oh-provision`](#deploying-from-nothing-oh-provision)
- [The bridge's state cannot be edited from the side](#the-bridges-state-cannot-be-edited-from-the-side)
- [Preparing to hand this to colleagues](#preparing-to-hand-this-to-colleagues)
- [The application host hung and had to be power-cycled](#the-application-host-hung-and-had-to-be-power-cycled)
- [Choosing models: the catalogue, the provider policy, the tier planner](#choosing-models-the-catalogue-the-provider-policy-the-tier-planner)

<!-- /toc -->

## Part 1 — LiteLLM proxy (the model gateway)

### Install

    uv tool install "litellm[proxy]" --with prisma --with "fastapi==0.115.6"

Both `--with` flags are load-bearing:

- without `prisma` → `ModuleNotFoundError: proxy_server` in DB mode
- without the fastapi pin → `ImportError: get_flat_dependant` (newer fastapi is
  incompatible with this litellm)

Postgres natively (no docker on this LXC): create user+db `litellm`, then run
`prisma db push --accept-data-loss --skip-generate`. The prisma-client-py
generator is not on PATH by default — prepend the uv tool bin dir first.

### Files

| Path | Purpose |
|---|---|
| `/etc/litellm/config.yaml` | model list + fallback chains |
| `/etc/litellm/.env` | provider keys, master key, DATABASE_URL, STORE_MODEL_IN_DB (mode 600) |
| `/etc/systemd/system/litellm.service` | runs litellm on port 4000, host 0.0.0.0 |

Keys are in `keys.md`. The tier rationale is in `README.md`.

### Non-obvious config requirements

- **Local Ollama models need `num_ctx` set explicitly**, or Ollama silently
  truncates to a small default. Verify the runtime value with
  `curl localhost:11434/api/ps` and read `context_length` — not what the model
  advertises.
- **`think: false` on qwen3**, or it spends 90s reasoning about "say ok".
- **Use the `ollama_chat/` prefix, not `ollama/`** — only the chat endpoint
  supports tool-calling.
- **Cap `timeout:` on flaky free providers.** Free Gemini returns HTTP 503 under
  load after ~37s; uncapped, every agent step stalls that long. We use 18s.
- **Pin `num_retries: 0` on very slow models** (e.g. `glm`), or the global
  `num_retries: 2` turns a 150s call into 7+ minutes.
- **`drop_params: true`** under `litellm_settings`, or providers reject params
  they do not implement.

### Fallback chains must alternate providers

Consecutive hops in a chain have to belong to **different** providers. `gemini` and
`bulk` are both Google on the same key — having them adjacent meant one Google 429
removed two hops at once and the request dead-ended with
`No deployments available for selected model`. Current order is
NVIDIA → OpenRouter → Mistral → Google(Gemma) → local.

Put slow-but-better models *after* fast ones, not before. MiniMax M3 (index 44,
~93s) placed second in `review` made every Gemini miss cost 110s+; as a later hop
it preserves quality without taxing latency.

`allowed_fails: 2` — one blip on a free tier should not sideline a deployment for
`cooldown_time` seconds.

### Disable streaming

`stream: false` on `agent_settings.llm` and on every profile. With streaming on,
a gap between chunks trips aiohttp's **socket read** timeout and the response dies
mid-stream (`Timeout on reading data from socket` from `async_data_generator`).
The per-model `timeout:` is the request timeout and does not cover that. Upstream
already forces `stream=False` for sub-agents.

### Local models: generous timeout, no retries, and a watchdog

`timeout: 300`, `num_retries: 0` on the Ollama aliases. They are the last-resort
floor, so a slow answer beats none, and cold start genuinely has to load an
11.4 GB model. Retrying a slow local model only multiplies the wait.

Ollama can wedge **silently**: service `active`, model loaded, CPU ~20%, and
`/api/chat` never answers — even for the small model, so it is not a cold start.
A restart clears it in seconds. Since local is the floor of every chain, this
breaks all fallbacks, so `/usr/local/bin/ollama-watchdog` probes every 10 minutes
and restarts on no answer within 90s.

### Reaping idle sandboxes: stop, never remove — and use long thresholds

`docker stop` is safe: `resume_sandbox` handles an `exited` container with
`container.start()`, and mounts survive intact (verified: `/health` and `/alive`
both 200 afterwards, all `/workspace` mounts present). `docker rm` is **not** safe
— it makes the conversation archived (HTTP 410) and unrecoverable.

OpenHands' own idle handling uses `container.pause()`, a cgroup freeze that keeps
the whole RSS allocated, so it does not free memory. That is why an external
reaper exists at all.

**The cost:** a conversation whose sandbox is stopped **silently swallows the next
message**. `send-message` returns `409 Sandbox is not running. Resume it first`
— there is no auto-resume and no queue, and the symptom looks exactly like a hang
(`updated_at` never moves). Diagnostic tell: `docker ps -a` shows a container
created hours ago but with a very short uptime, meaning it was stopped and
resumed.

So reaping is **pressure-driven, not timed**: nothing is stopped while free memory
is comfortable, and stopped sandboxes are **resumed** once available RAM passes
6 GB — which closes the message-loss window by itself. Only below 3 GB available
does it stop the longest-idle sandboxes, oldest first, until back above 5 GB,
skipping anything idle under 45 minutes or still writing logs.

`oh-conversation-monitor` additionally flags any conversation whose
`sandbox_status` is not RUNNING, stating explicitly that sends are dropped rather
than queued and that the typed text has to be re-sent.

There is no clean way to post a system note into the chat itself: the only write
path is `send-message`, which injects a *user* message and makes the agent respond
to it.

### Verify with a script, not inline shell

`llm-verify` on the model gateway calls every alias and prints what actually served it.
Inline `curl | python3` one-liners misreported healthy aliases as `FAIL` because
an unquoted `$r` containing JSON gets word-split by the shell. Verification code
that can lie is worse than none.

### Virtual keys

Generate a scoped key for OpenHands (free aliases only) and a separate
budget-capped key for paid models via `POST /key/generate`, passing `models`,
`key_alias` and optionally `max_budget`.

**Every time you add an alias to config.yaml you must widen the scoped key** via
`POST /key/update`, otherwise the agent gets a 401 that looks like a model
problem.

### Current fallback chains

Each alias falls back left to right; every chain terminates at a local model, so
nothing ever hard-fails — it only gets quieter. **Mistral is used heavily** as
the second or third hop in most chains.

    reasoning        -> gemini, mistral, bulk, agent
    review           -> smart-reserve, mistral, bulk, agent
    smart-reserve    -> smart-reserve-or, reasoning, mistral, agent
    smart-reserve-or -> reasoning, mistral, agent
    mistral          -> reasoning, devstral, agent
    devstral         -> mistral, agent
    gemini           -> mistral, agent
    bulk             -> mistral, agent
    agent            -> bulk, reasoning
    code             -> devstral, bulk, agent
    fast             -> agent
    vision           -> bulk           (multimodal only, never chain to text-only)
    auto             -> mistral, smart-reserve, agent
    glm              -> review, smart-reserve
    deep-review      -> review, smart-reserve
    cloud-fast       -> fast
    openrouter       -> smart-reserve

    cooldown_time: 60   allowed_fails: 1   num_retries: 2

Read the live version any time:

    ssh root@192.168.1.152 "pct exec 104 -- sed -n '/^router_settings:/,/^litellm_settings:/p' /etc/litellm/config.yaml"

---

## Part 2 — OpenHands (the agent host)

### Run it with a plain `docker run`, not the CLI wrapper

`openhands serve --mount-cwd` **overwrites `SANDBOX_VOLUMES`**, so extra mounts
are impossible through it. Dropping the flag makes the CLI not pass the variable
at all. The working answer is a direct `docker run` in
`/etc/systemd/system/openhands-serve.service` — see that file for the current
canonical command. Two flags there are easy to lose and hard to diagnose:

- `--add-host=host.docker.internal:host-gateway` — without it the app cannot
  reach the sandboxes it just started (`Name or service not known`).
- `OH_PERMITTED_CORS_ORIGINS_0..2` — the app propagates these into every sandbox
  as `OH_ALLOW_CORS_ORIGINS_*`. Without them the frontend's calls to the sandbox
  port are blocked by CORS and the "Changes" tab shows `Network Error`. The env
  is baked in at **container creation**, so only conversations started after a
  restart get it.

### Settings: use the API, never edit the file

`/root/.openhands/settings.json` is owned by the app and gets overwritten —
manual edits silently revert. Read and write from inside the container:

    docker exec openhands-app curl -s http://localhost:3000/api/v1/settings
    docker exec openhands-app curl -s -X POST http://localhost:3000/api/v1/settings \
      -H 'Content-Type: application/json' -d '{"agent_settings_diff": {...}}'

Settings that matter here:

| Setting | Value | Why |
|---|---|---|
| `condenser.keep_first` | **8** (default 2) | keeps the first events — task, auto-injected `AGENTS.md`, first exploration — out of history compaction. With 2 the agent forgets the stack mid-task. |
| `condenser.max_size` | 240 | events before compaction |
| `enable_sub_agents` | true | enables the `task` tool |
| `enable_switch_llm_tool` | true | lets the agent change profile mid-task |
| `mcp_config` | proxmox, playwright, context7, serverkit | GUI MCP is a separate store from the CLI's `mcp.json` |
| `disabled_skills` | 23 names | must be set in **both** top-level `disabled_skills` and `agent_settings.agent_context.disabled_skills` — the code unions them. Names must match exactly, hyphens not underscores (`azure-devops`, not `azure_devops`); a mismatched name is a silent no-op. |

LLM profiles use their own endpoint:
`POST /api/v1/settings/profiles/<name>` with `{"llm":{...},"include_secrets":true}`.

### Persistent sandbox state

Sandboxes are ephemeral (`oh-agent-server-*`, one per conversation), so anything
that must survive is mounted from the host:

| Host (the agent host) | In sandbox | Contents |
|---|---|---|
| `/mnt/mega/<project>` (one entry each) | `/workspace/<project>` | the projects (NFS from VM 105) |
| `/root/oh-workspace/conversations` | `/workspace/conversations` | conversation logs, kept out of the MEGA root |
| `/root/oh-workspace/bash_events` | `/workspace/bash_events` | sandbox bash events |
| *(not mounted — from the image)* | `/workspace/project` | private per-conversation scratch |
| `/root/.openhands/skills` (ro) | `~/.openhands/skills` | our skills |
| `/root/.openhands-sandbox-home` (rw) | `~/.openhands` | `profiles/`, `cache/`, `agents/` |
| `/root/oh-subagents` (ro) | *(app container venv)* | sub-agent definitions |

**Trap:** mounting only `~/.openhands/skills` makes Docker auto-create the parent
`~/.openhands` as `root:root`. The sandbox runs as uid 10001, so it can no longer
create its own `profiles/` and `cache/`, and every conversation dies with
`PermissionError`. Mount the parent read-write too, as above.

**Second trap (solved — do not undo it):** mount projects **individually**, not
the whole tree. `SANDBOX_VOLUMES=/mnt/mega:/workspace` made `/workspace/project`
a subdirectory of a shared host mount, so Plan mode's
`/workspace/project/.agents_tmp/PLAN.md` was overwritten between parallel
conversations. `working_dir='/workspace/project'` is hardcoded in
`sandbox/docker_sandbox_spec_service.py` and there is no env var — but the path
was never the problem, the mount was. Upstream declined to add per-sandbox
workspaces (issue #13520, NOT_PLANNED).

With per-project mounts, `/workspace` is image-local, so `/workspace/project`
comes from the image already owned by uid 10001 and is private per sandbox.
`conversations/` and `bash_events/` are redirected to `/root/oh-workspace/` so
they stop polluting the MEGA-synced projects root. Adding a project = one entry
plus a unit restart.

Because the scratch dir is now ephemeral, the workspace orientation text (project
paths, PHP/Laravel-not-Ruby, the ServerKit path warning) lives in
`agent_context.system_message_suffix` instead of a scratch `AGENTS.md`. That is
more reliable anyway — it lands in the system prompt regardless of cwd.

### Sub-agents and their models

Each sub-agent is a Markdown file with frontmatter. `model:` takes an **LLM
profile name** (not a model string); `inherit` uses the parent's LLM.

The GUI path only registers **built-in** definitions from
`openhands/tools/preset/subagents/` inside the app container. File-based
project/user definitions in `~/.openhands/agents/` are **never loaded** —
`load_file_based_agents` is not called anywhere in the app server. So to
customise them, copy that directory out and mount it back over the venv path:

    docker cp openhands-app:/app/.venv/lib/python3.13/site-packages/openhands/tools/preset/subagents/. /root/oh-subagents/
    # edit the model: fields, add your own .md files, then add the :ro mount to the unit

Current assignment — expensive judgement vs cheap volume:

| Sub-agent | Profile | Rationale |
|---|---|---|
| `code-reviewer` (ours) | `litellm_review` | reviewing finished work is where quality pays off |
| `code-explorer` | `litellm_agent` | reads many files, high volume, low judgement |
| `bash-runner` | `litellm_agent` | runs commands and summarises output |
| `web-researcher` | `litellm_agent` | summarises fetched pages |
| `general-purpose` | inherit | parent decides |

Also available per sub-agent: `tools`, `skills`, `mcp_config`,
`max_iteration_per_run`, `max_budget_per_run` (USD cap), `permission_mode`.

**Do not set `skills:` in these definitions.** An unresolvable skill name raises
`ValueError` and breaks conversation creation outright. Put the guidance in the
system prompt body instead.

**Upstream bug — encrypted profile keys.** Profile JSONs store `api_key`
Fernet-encrypted (`gAAAAA...`). The sub-agent factory loads the profile and
forwards the key **without decrypting it**, so LiteLLM rejects the call:

    LiteLLM Virtual Key expected. Received=gAAAAA..., expected to start with 'sk-'

Workaround: write the plaintext key into the profile files the sub-agents use
(`/root/.openhands-sandbox-home/profiles/litellm_{review,agent}.json`). Re-check
after editing a profile through the UI — it re-encrypts.

### Behaviour layer

Skills live in `/root/.openhands/skills/<name>/SKILL.md`; frontmatter needs
`name` + `description`, and the description is what decides when it triggers.
Ours: `project-selection`, `model-tiering`, `language-consistency`,
`serverkit-testing`, `self-infrastructure`, plus the caveman/ponytail sets.

Workspace orientation — project paths, PHP/Laravel-not-Ruby, the ServerKit path
warning — lives in `agent_context.system_message_suffix`, set through the
settings API. It reaches the model as *fact* in the system prompt rather than as
an instruction it may ignore; this is what stopped the agent hallucinating a
Ruby/Rails stack for a PHP/Laravel project.

It used to be an `AGENTS.md` in the scratch directory, because `AGENTS.md` is
auto-injected but **only from the conversation's root directory**. That stopped
working once the scratch dir became per-conversation and ephemeral (see the
per-project mount fix above), so the text moved into the suffix — which is more
reliable anyway, being independent of the working directory. A project's own
`AGENTS.md` / `CLAUDE.md` still only enters context once you are working inside
that project.

### The api_key lives in THREE stores — audit all of them

A stale key in one store while the others are correct produces the most
confusing failure in this stack: the message is accepted, nothing happens, and
there is **zero** LiteLLM traffic (the call fails locally before any HTTP).

| Store | Path | Used by |
|---|---|---|
| agent settings | `settings.json` → `agent_settings.llm.api_key` | conversations with no active profile |
| profile registry | `settings.json` → `llm_profiles.profiles.<name>.api_key` | conversations launched on a profile — the normal case |
| sandbox profile files | `/root/.openhands-sandbox-home/profiles/<name>.json` | `switch_llm`, sub-agents |

Repair via `POST /api/v1/settings/profiles/<name>`, never by editing the file.
`Failed to decrypt secret value (setting to None)` in the sandbox log is a real
symptom of this, not noise.

Sub-agent profiles additionally need the key in **plaintext** in the sandbox
profile file, because the sub-agent factory forwards it without decrypting.

### Writing rules a weak model will actually follow

Two habits, both learned from failures with Nemotron 3 Ultra (index 38):

**Write the rule in the target language.** "Reply in Ukrainian" written in English,
inside an otherwise all-English prompt, was ignored — the model answered in
Russian. The system prompt contained no Ukrainian for it to imitate, while the
only Ukrainian in context was one short user message against ~12k tokens of
English. Restating the rule *in Ukrainian* fixed it. Same principle applies to
tone or formatting rules.

**Name the wrong output, not just the right one.** "Ukrainian" is under-specified
for a model with a strong Russian prior — it collapses to "Slavic Cyrillic" and
resolves to Russian. The rule now forbids Russian explicitly and lists checkable
form pairs (`что/это/находится` → `що/це/знаходиться`). A rule the model can
self-check against beats a semantic label it has to interpret.

The same two habits apply to the tool-choice and failure-handling rules: each
names the specific wrong behaviour that was actually observed, rather than
stating a general preference.

### Rules that must never be broken go in the suffix, not in a skill

`agent_context.system_message_suffix` outranks `<REPO_CONTEXT>`, where skill
content lands. Language, tool-choice, and failure-handling rules all had to be
moved there after being demonstrably ignored as skills. Every such rule must
also be repeated in each `/root/oh-subagents/*.md`, since sub-agents inherit
neither the suffix nor the parent's skills.

A skill that advertises capabilities the agent should rarely reach for (e.g.
`self-infrastructure` describing proxmox access) must be **trigger-gated** via a
`triggers:` list in its frontmatter, or it will steer ordinary tasks the wrong
way.

### How skill content actually reaches the model

From `sdk/skills/skill.py`: a skill in **agentskills format** only gets its
name+description listed in `<available_skills>`, and the agent must choose to
read the body (progressive disclosure). A skill with **no triggers** gets its
**full content injected into `<REPO_CONTEXT>`** and is always active. Ours have
no triggers, so they are always in context.

Being in context is still not the same as being obeyed. For rules that must never
be ignored (language, safety, hard constraints), use
`agent_context.system_message_suffix` — the system prompt outranks
`<REPO_CONTEXT>`.

**Sub-agents inherit neither the suffix nor the parent's skills.** They build
their own `AgentContext` from `agent_def.system_prompt`, so any such rule must be
repeated in each `/root/oh-subagents/*.md` body. Forgetting this is why sub-agent
reports came back in the wrong language while the main agent behaved.

Skill and settings changes apply to **new conversations only** — never
retroactively to a running one.

---

## Part 3 — code-server (the agent host)

`/opt/stacks/code-server/compose.yaml`, port 8443. Two path surprises in this
image: the binary is at `/app/code-server/bin/code-server` (not on PATH), and
extensions land in `/config/.local/share/code-server/extensions/`, not
`/config/extensions`.

    docker exec code-server /app/code-server/bin/code-server --install-extension Continue.continue

Continue's config is `/config/.continue/config.yaml` (HOME=/config), pointing at
the LiteLLM aliases with the scoped key. **Update it whenever aliases are
renamed** — a stale alias just fails quietly inside the editor.

## Reapplying the whole OpenHands configuration

Two idempotent scripts on the devtools host (the agent host). Run them after any change to
skills, sub-agents or profiles, and whenever behaviour looks wrong:

```bash
oh-apply-config    # applies: skill triggers, sub-agents, LLM profiles, condenser,
                   # built-in critic — then calls the verifier
oh-verify-infra    # read-only: PHP test channel, serverkit MCP tools, ntfy, timers
```

`oh-apply-config` changes nothing on a second run; it reports `[ok]` for what already
matches and `[->]` for what it had to change. Sub-agent files are picked up by the next
conversation, profiles and settings take effect immediately.

Supporting pieces, in case one needs fixing directly:

| path | host | what it is |
|---|---|---|
| `/root/.openhands/skills/00-defaults.md` | 109 | always-on rules (laziness ladder, no-commit, language) |
| `/root/.openhands/skills/*/SKILL.md` | 109 | topic skills; need `triggers:` to auto-inject |
| `/root/oh-subagents/*.md` | 109 | sub-agents, mounted over the container presets |
| `/usr/local/lib/oh-settings-patch.py` | 109 | condenser + critic, via `agent_settings_diff` |
| `/opt/stacks/serverkit-mcp/` | 109 | MCP wrapper; `server.py` |
| `/opt/stacks/serverkit-mcp/id_sk` | 109 | key for the test channel (mode 0600) |
| `/usr/local/bin/sk-run` | 247 | forced command; the whitelist for that key |
| `/opt/stacks/ntfy/` | 109 | push notifications, port 8934 |

After editing `server.py`:
`cd /opt/stacks/serverkit-mcp && docker compose up -d --build`.
After editing `sk-run`: nothing to restart, the next SSH call picks it up.

Added later, same host (109) unless noted:

| path | what it is |
|---|---|
| `/opt/stacks/searxng/` | SearxNG, port 8936; needs `formats: [html, json]` and `limiter: false` |
| `/opt/stacks/websearch-mcp/` | our MCP wrapper, port 8937: `web_search`, `fetch_page`, `search_and_read` |
| `/usr/local/lib/oh-mcp-register.py` | registers an MCP server without dropping the existing ones |

Web search needs no key: SearxNG aggregates Google/Bing/DuckDuckGo locally. The
`search_api_key` field in OpenHands settings stays empty on purpose — it is for Tavily,
which is paid.

## The Telegram bridge and the services around it

All of it on the agent host, in docker, with `restart: unless-stopped`.

| stack | port | what it is |
|---|---|---|
| `studio-bridge` | — | the Telegram ↔ OpenHands bridge, 25 commands |
| `serverkit-mcp` | 8933 | MCP over ServerKit, plus running tests inside the application's container |
| `websearch-mcp` | 8937 | `web_search`, `fetch_page`, `search_and_read` |
| `searxng` | 8936 | metasearch; `formats: [html, json]` and `limiter: false` are mandatory |
| `ntfy` | 8934 | push to the phone, topic `openhands` |

Bot commands: `/new`, `/active`, `/list`, `/sync [n] [force]`, `/reload`, `/history`, `/profile`,
`/confirm never|risky|always`, `/yes`, `/no`, `/shot`, `/subs`, `/stop`, `/pause`, `/resume`, `/diff`,
`/cost`, `/who`, `/orphans`, `/close`, `/delete`, `/unbind`, `/open`, `/pair`, `/id`.

Configured through the `studio-bridge` stack's `compose.yaml`:

| variable | default | what for |
|---|---|---|
| `TOOL_EVENTS` | summary | `all` — every tool call, `off` — none |
| `STREAM_DELTAS` | on | stream the answer as it arrives (by editing the message) |
| `RICH_TABLES` | on | real Telegram tables instead of monospace |
| `ASK_BUTTONS` | on | option buttons when the agent asks |
| `AUTO_CLOSE_TOPIC` | off | close the topic when the conversation ends |
| `POLL_RUNNING/IDLE/DONE` | 12/30/30 | the polling interval — a safety net behind the webhooks |
| `EVENT_WINDOW` | 400 | how many events to read at most in one pass |
| `SYNC_HISTORY_MESSAGES` | 12 | how deep `/sync` reproduces history |

Steps for the group that cannot be done from code:

1. `/pair` in the group (preceded by `/open` in an already-bound chat, if pairing is closed);
2. make the bot an **administrator** with **Manage Topics**, or topics cannot be created;
3. @BotFather → Bot Settings → **Group Privacy → Turn off**, or the bot does not see ordinary text in
   the group and your messages never reach the agent.

Backup: `stacks-backup` daily at 04:10 → the mirror. `host-scripts/` and `systemd/` are in there too, so
restoring does not require remembering what lived where.

## The working directory and the weight of the fixed part of the prompt

Two things that break silently: the agent does not see the projects' rules, and every request carries
tens of thousands of tokens of tool schemas it does not need. Both live in
`/etc/openhands/app-server.env`, which `oh-apply-config` writes (step 7), and both are checked by
`oh-verify-infra`.

### Why `/workspace` specifically

The sandbox's `working_dir` decides both the terminal's directory and where OpenHands looks for
`AGENTS.md`, `CLAUDE.md` and `.agents/skills`. The stock value is `/workspace/project`, an empty
directory from the image, so project rules were never read. The projects are mounted separately under
`/workspace`, and nothing is loaded into the prompt in advance — the agent sees a file only when it
reads one. That is why a shared directory does not inflate the context: `/workspace` gives access to
every project and the shared layer at once, and you pay only for what is read.

```ini
# /etc/openhands/app-server.env — managed by oh-apply-config
OH_SANDBOX_SPEC_KIND=openhands.app_server.sandbox.docker_sandbox_spec_service.DockerSandboxSpecServiceInjector
OH_SANDBOX_SPEC_SPECS_0_ID=ghcr.io/openhands/agent-server:1.36.0-python
OH_SANDBOX_SPEC_SPECS_0_COMMAND_0=--port
OH_SANDBOX_SPEC_SPECS_0_COMMAND_1=8000
OH_SANDBOX_SPEC_SPECS_0_WORKING_DIR=/workspace
OH_SANDBOX_SPEC_SPECS_0_INITIAL_ENV={"OPENVSCODE_SERVER_ROOT":"…","OH_CONVERSATIONS_PATH":"/oh-state/conversations",…}
OH_APP_CONVERSATION_KIND=openhands.app_server.app_conversation.live_status_app_conversation_service.LiveStatusAppConversationServiceInjector
OH_APP_CONVERSATION_INIT_GIT_IN_EMPTY_WORKSPACE=0
```

The spec has to be written out in full: the `OH_*` parser builds the list from `_0` keys rather than
merging them with `get_default_sandbox_specs()`, so any omitted field silently falls back to the model's
default.

### Three traps without which this does not work

1. **An empty `.git` directory is mounted read-only at `/workspace/.git`.** The agent server
   unconditionally runs `git init` in the working directory (for the Changes tab). Any repository at
   `/workspace` switches rule discovery to `git ls-files`, which reports each project as one nested
   repository rather than its files — so zero rules are found. When git fails there, discovery falls back
   to walking the filesystem (34k files, 1.6 s per conversation start). The projects' own git is
   untouched; the price is that the Changes tab for `/workspace` does not work, which is no loss.
2. **`INIT_GIT_IN_EMPTY_WORKSPACE` in the unit is a dead variable.** In 1.36 nobody reads it; the live
   field is `OH_APP_CONVERSATION_INIT_GIT_IN_EMPTY_WORKSPACE`.
3. **`OH_WEB_URL` must resolve from inside the sandbox.** The application's own MCP address is built from
   it (`web_url + /mcp/mcp`). A hostname that does not resolve made `MCPError: MCP Connection Failure`
   take away **all** MCP tools including serverkit, and part of `POST /api/conversations` returned 500.
   Hence an address that resolves.

`conversations/` and `bash_events/` were moved to `/oh-state/`, because `/workspace` is walked on every
conversation start and the conversations directory grows without limit.

### What the fixed part costs

Measure from the conversation's own `SystemPromptEvent`, not from estimates:

| what | tokens |
|---|---|
| system prompt | 3,934 (not configurable) |
| tool schemas, as they were (108) | 39,130 |
| tool schemas, as they are (45) | 14,206 |

Removed: `proxmox` (44 tools — container management is my tool, not the agent's) and `playwright` (24,
duplicating the built-in `browser_tool_set`). Kept: `serverkit`, `context7`, `websearch`. `mcp_config` is
global: profiles carry only the LLM, and while the agent has `filter_tools_regex`, it is absent from the
settings schema — so individual tools cannot be removed, only a whole server. Prompt caching does not
work on the free NIM route (`cache_read_tokens: 0`), so these tokens are paid every time.

### What to do after an OpenHands upgrade

The agent-server image is written into the env file, so an upgrade can leave it behind:

```bash
oh-apply-config        # regenerates the image in app-server.env and restarts if it changed
oh-verify-infra        # says separately if the image drifted or git returned to /workspace
```

`oh-verify-infra` fails on: `working_dir` not being `/workspace`; the image in env differing from what
the server would give; `/workspace` having become a git repository; `MCPError` in the sandbox log; more
than 60 tools in a conversation.

### What else is paid per request: `dynamic_context`

Tool schemas are not the whole fixed part. Alongside the system prompt travels `dynamic_context` from
three sources (measured from `SystemPromptEvent`):

| part | from | was | became |
|---|---|---|---|
| `REPO_CONTEXT` | `CLAUDE.md` + `AGENTS.md` of the working directory | 11,762 B | 11,541 B |
| `SKILLS` | skill descriptions (bodies only on invocation) | 5,751 B | 2,619 B |
| outside the tags | `system_message_suffix` + the always-on `00-defaults` | 6,105 B | 2,268 B + 3.4 KB |

Three conclusions, each of which had been costing tokens on every request:

1. **The language rule was written three times** — twice in the suffix and again in `00-defaults`. One
   short statement remains in `00-defaults`; the suffix keeps only what is not duplicated: how to react
   to a tool failure, that project files are local, and the map of `/workspace`.
2. **The suffix lived only in settings**, i.e. in whatever the UI last saved. The canonical text now lives
   in `/etc/openhands/system-suffix.md`, and `oh-suffix-patch.py` pushes it into both backends (step 4b of
   `oh-apply-config`). `canvas-verify` compares length rather than "set / not set" — two different texts
   are both "set".
3. **The suffix contained a stale map**: paths from before the libraries moved into `libs/`. The
   always-on context was teaching the agent wrong paths.

### The trap: the skills snapshot in settings

`agent_settings.agent_context.skills` is a **copy of the skills' content**, taken when the settings were
last saved. The bridge copied `agent_settings` into every new conversation along with that snapshot, so:

- edits to `00-defaults.md` had no effect (2,850 B in the snapshot against 3,514 B on disk);
- the shortened descriptions of 14 skills had no effect — the old, long ones travelled instead.

This is only visible through `dynamic_context`: the file on disk is short while the description in the
conversation is long. Fixed from both sides: the bridge no longer sends `agent_context.skills` (the
server reads the disk itself, since `load_user_skills` / `load_project_skills` are on), and the snapshot
in settings was refreshed with a `PATCH`. The legacy backend never suffered from this — its snapshot is
always empty.

### Tool sets per topic (`/tools`)

MCP schemas are paid on every request, not when a tool is needed. So the bridge has profiles, and a
topic's binding remembers its own:

| profile | what is inside | tokens/request |
|---|---|---|
| `full` | everything + `browser_tool_set` + context7 | 22,237 |
| `frontend` | browser and docs, serverkit removed | 19,558 |
| `backend` | no browser, no library docs | 17,368 |
| `lite` | terminal + file_editor only | 11,308 |

`frontend` was byte-identical to `full` at first, saving nothing; serverkit was removed from it — a dev
server is not needed for layout work.

**Switching backends in a topic** (`/backend app|canvas`) used to leave the old backend's conversation id
in the binding: the topic said "canvas" and pulled a legacy conversation, and the log carried
`404 Conversation not found` every 1.5 s. Switching now unbinds the conversation (it stays where it was
created) and says how to pick it up again. The poller heals this too: a 404 on a bound conversation
unbinds it with an explanation in the topic, instead of logging forever.

**Thoughts no longer flood the chat.** A step where the agent said nothing aloud used to be posted as its
own message every time — with polling that is a stream. It is now one message, edited no more often than
`THINK_EDIT_SECONDS` (30 s), and **deleted** when the agent answers. Hooks are not posted at all
(`HookExecutionEvent` is not in the interesting list), but a hook's refusal is visible — it arrives as
`UserRejectObservation`, so you see that a git write was blocked.

### Project rules: what stays in `CLAUDE.md`

`CLAUDE.md` travels in every request, so it keeps the product, the layout, the stack and the domain
vocabulary. The rest moved into project skills (loaded on invocation) and into `docs/OPEN_WORK.md`:

| file | was | became |
|---|---|---|
| `kontrl/CLAUDE.md` | 15,210 B | 6,066 B |
| `vicus/CLAUDE.md` | 9,623 B | 4,548 B |

New project skills: `kontrl-decisions`, `kontrl-practices`, `vicus-decisions`, `vicus-practices`.
`AGENTS.md` was cleaned too — only environment facts remain, with the details in the practices skill.

Together: kontrl 25,581 → **22,398** tokens per request, vicus 23,960 → **21,807**.

### Canvas hooks: refusal instead of a request

Canvas runs `pre_tool_use`, `post_tool_use` and `user_prompt_submit` hooks; type `command`, exit code
**2** = refusal, or `{"decision":"deny","reason":…}` on stdout. The hook receives on stdin an event with
`tool_name`, `tool_input` and `working_dir`.

So the rule "nothing enters git without permission" is no longer only a request in the prompt:
`/root/.openhands-canvas/hooks/deny-git-writes.py` refuses `commit`, `add`, `push`, `reset`, `checkout`,
`switch`, `stash`, `clean`, `rebase`, `revert`, `merge` and their like, while leaving reads
(`status`, `diff`, `log`, `show`, `ls-files`) free.

The trap is **where** Canvas reads hooks from: the server-side loader looks only at
`{project_dir}/.openhands/hooks.json`, while the user-level `~/.openhands/hooks.json` is marked "future"
in the code — the global file does not work. Hence two delivery paths:

- **Telegram**: the canonical config lives in `/root/canvas-workspace/hooks.json`, is mounted into the
  bridge as `/hooks.json:ro`, and the bridge passes it in the `hook_config` field — this works for any
  working directory, sub-packages included;
- **GUI**: `oh-hooks-apply` lays the same config into `{project}/.openhands/hooks.json` for **all**
  projects (17 at the moment: the applications, `libs/*`, `components/*`), step 4c in `oh-apply-config`,
  so a new project is picked up on its own.

The files live **only in the copy on the app host** — the one the containers mount. To stop them
spreading, the generator appends `-dnG:.openhands` to every sync's `.megaignore` (the same line is in
`~/.megaCmd/.megaignore.default` and at the root on the PC), and for git repositories `.openhands/` goes
into `.git/info/exclude`, which is local and not committed. Verified: `mega-ls /Domains/kontrl/.openhands`
does not exist, and `git status` in kontrl and vicus is clean.

Checking the UI path — with the same request the UI itself makes:

```bash
curl -s -X POST -H 'Content-Type: application/json' -H "X-Session-API-Key: $KEY" \
  -d '{"project_dir":"/workspace/components/vue-block-builder"}' \
  http://localhost:8000/api/hooks     # → hook_config with deny-git-writes
```

Verified two ways: an event on stdin (`git status` → 0, `git add -A` → 2) and a live conversation with a
temporary hook on a harmless marker — `HookExecutionEvent` and `UserRejectObservation` appeared in the
events, and the agent received `Action rejected: …` verbatim.

### The project list in Canvas is an API, not a directory scan

`GET /api/workspaces` used to return `{"workspaces": [], "workspaceParents": []}`, which is exactly why
the workspace picker showed a flat scan where `@foundation` and `php-foundation` stood next to the
applications themselves. Registered explicitly:

- workspaces: `kontrl`, `vicus`, `free-llm` — by `/workspace/*` paths, because that is what the
  shared-code map, the skills and the suffix call them;
- parent directories: `libs`, `components` — libraries show up grouped rather than as products.

This survives a container recreate (the state is in `/root/.openhands-canvas`).

### A conversation on `/workspace` sees no project's rules

Canvas reads the `CLAUDE.md` / `AGENTS.md` of the **working directory**, not of the tree below it. For a
conversation bound to `/workspace` (several projects at once), `REPO_CONTEXT` is only the always-on
`00-defaults`, 3,995 B, and `SKILLS` holds no project skills. Cross-project work was therefore done
blind. Now `/root/canvas-workspace/AGENTS.md` is mounted there: what lies where, what to read before
editing each project, and that consumers of shared code come from `free-llm/shared-map.md` rather than
from grep.

## The model layer: what, where and why

One place to look when the question is "which model is responsible for what". Below are the details and
the raw measurements; here is the map and the reasons.

### Where this lives

| what | where | how to change it |
|---|---|---|
| the LiteLLM proxy | the model gateway (`192.168.1.162:4000`), config `/etc/litellm/config.yaml` | edit + `systemctl restart litellm` |
| provider keys | `/etc/litellm/.env` on the model gateway | same place; they never reach a conversation |
| our own keys for the proxy | `free-llm/keys.md` (mode 600) | `POST /key/update` with the master key |
| config backup | `free-llm/devtools-stacks/litellm/config.yaml`, timer `litellm-config-backup` on the Proxmox host | runs daily; by hand — `litellm-config-backup` |
| rules for the agent | the `model-tiering` and `side-calls` skills | `/root/.openhands/skills/`, duplicated into the Canvas copy |
| local models | ollama on the same model gateway (`qwen3:14b/8b/4b`, `qwen2.5-coder:7b`) | `ollama pull/rm` |

### The roles, and why these models

| role | model | why it |
|---|---|---|
| `plan` | Nemotron 3 Ultra 550B (NIM) | the strongest of the free ones, and in NIM the limit is on requests only (40 RPM), not tokens — planning is a handful of requests, so the ceiling is out of reach |
| `reasoning` | the same | the bulk of the work: 2–5 s per step, free, no token ceiling |
| `code` | ling-3.0-flash:free (OpenRouter) | the only free coding model that produced correct code in 1 s; 262k context |
| `fast` | Ministral 3 3B (Mistral) | 0.3 s and $0.1/1M — cheaper than anything else equally fast; 12.5 requests/s |
| `review` | DeepSeek V4 Pro via OpenRouter | the best judge we have, and **3.6 s against 100 s** for the same model via NIM; ~$0.012 per pass, and a review happens once or twice per task |
| `cheap` | Gemma 4 31B (Google) with automatic escalation | side calls: 14,400 requests/day, and on oversized text the router goes higher by itself |
| `image` | gemini-3.1-flash-lite-image (OpenRouter) | we have no free image models at all; this is the cheapest that works — $0.034 per image |

### Why the fallbacks are ordered this way

The rule: **free and fast → free and slow → paid (within $0.50/day) → local.**

Why local models come last rather than "cheap, therefore first": 15–78 s measured for an eight-token
answer from `qwen2.5-coder:7b`. A free cloud model at 38 s is both faster and far stronger. That is why
even `deepseek-v4-pro` through NIM, with its 100 s, stands **above** a local one.

Why different providers' baskets are mixed into every chain: their limits are independent. NIM — 40
requests/min per account; OpenRouter — 20/min and ~1,000 per day **for each free model**; Google — its own
counter per model; Mistral — $10 of credit per month. When one runs out, the rest still work.

### What to do with this in practice

- Long mechanical work — `reasoning`: free and without a token ceiling.
- Planning — `plan`, review — `review` (paid, but it is a few requests).
- Side tasks (summarising a file, a title, a commit message, translating strings) — **not in the
  conversation's context** but as a separate call on `cheap`. This saves ~22,000 tokens of constant
  context on every such action and does not inflate the history.
- Images — `gen-image` inside the agent's container (the key is in the environment, not in the
  conversation).

### How much we actually consume

Measured on our own conversations: **82,000–265,000 input tokens per minute** at the peaks of agent work,
3–9 requests per minute. That is exactly why providers with a per-minute token ceiling are no good for
the agent's steps: Gemma (16k TPM) is 5–16× short, Groq (12k) is 22× short, and even Flash Lite with its
250k TPM hits the wall at a 265k peak. NIM works precisely because its ceiling is on the number of
requests only.

Verified in a separate experiment that both of Google's mechanisms are real: a single 16.5k-token request
is refused even in an empty minute, and two of 8k back to back give a 429 on the second — so both the
size of an individual request and the per-minute sum are counted.

### Model tiers: verified quotas and the fallback order

The `model-tiering` skill named the profiles `litellm_reasoning`, `litellm_agent`, `litellm_review`, which
**do not exist** — so `switch_llm` failed when following the instructions, and the whole plan → code →
review cycle never happened. The real names: `plan`, `reasoning`, `code`, `bulk`, `fast`, `review`,
`plan-paid`, `review-paid`. Verified in a live conversation: the agent ran `switch_llm` to `plan` by
itself, then to `code`, and accounting followed the profiles (`profile:plan` as its own key in
`usage_to_metrics`).

Quotas, verified 2026-08-05:

| provider | what it gives | conclusion |
|---|---|---|
| NVIDIA NIM (free) | **40 RPM** — the only confirmed limit | the main working tier: 707 requests and 20.3M tokens went through without hitting a wall |
| OpenRouter (free) | 20 RPM, **1,000 requests/day** (at ≥$10 lifetime; otherwise 50) | the same nemotron as in NIM → the first fallback |
| Mistral | **$10/month**; devstral $0.4/$2 per 1M, ministral-3b $0.1, 8b $0.15 | `code` and `fast`, but this is real money |
| Google AI Studio | gemma-4-31b, no limits in the documentation | a fallback; the numbers still to be pinned down in AI Studio |
| Groq (free) | llama-3.3-70b: 30 RPM, **12,000 TPM / 100,000 TPD** | **unusable for the agent** — 12k TPM is less than one of our requests |

Because of this, `cloud-fast` (Groq) and `mistral` (mistral-medium-latest — 25,000 TPM, where one request
nearly fills the minute) were removed from the chains. Groq stayed where its limits genuinely fit —
`transcribe` (whisper, 7,200 audio-seconds/hour). The local models were renamed to `code-local` /
`fast-local` and stand **last**: 15 s measured for an eight-token answer, 78 s in another run.

Google's limits (from AI Studio, provided by the owner):

| model | RPM | TPM | RPD |
|---|---|---|---|
| Gemma 4 26B / 31B | 30 | **16,000** | 14,400 |
| Gemini 3.5 Flash | 5 | 250,000 | **20** |
| Gemini 3.5 Flash Lite | 15 | 250,000 | 500 |
| Gemini 3.6 Flash | 5 | 250,000 | **20** |

So **gemma is unusable for us**: 16k TPM is less than one of our requests (~22k) — the same trap as with
Groq, and 14,400 requests a day are worth nothing if not one of them fits. The usable Google tier is
`gemini-3.5-flash-lite` (250k TPM, 500 requests/day), so that is what stands in the chains, not gemma.

**The same model at two providers can differ 45-fold.** DeepSeek V4 Pro: 110 s for a one-word answer via
NIM, 2.4 s via OpenRouter. So `review` moved to OpenRouter ($0.43/$0.87 per 1M, i.e. ~$0.01 per pass), and
the free slow route stayed under the name `deep-review`.

Along the way a classic mistake turned up: in the `review` entry the model was changed to OpenRouter but
the **key was left as NVIDIA** — authorisation failed and the router quietly slid back to NIM. The symptom
was exactly the one we set out to cure: 103 s per pass. The moral: after changing a provider, check what
`d["model"]` answered, not what the config says.

### Free limits are counted **per model**, which is why the bench is deep

OpenRouter's wording — "if you are using a free model variant (with `:free`), the following limits apply"
— and Google's table, where 26B and 31B have separate counters, mean one thing: every free model is its
own basket of roughly 1,000 requests/day. At first the chains held two such models; now eight.

The key to why half of them looked broken at first: **reasoning models spend the answer budget on
thinking** and return empty content when `max_tokens` is small. With `max_tokens=600` the same models
answer correctly:

| alias | model | latency |
|---|---|---|
| `omni` | nemotron-3-nano-omni-30b:free | 0.5 s |
| `gemma-or` | gemma-4-26b:free via OpenRouter | 0.4 s |
| `flash-lite` | Gemini 3.5 Flash Lite (Google direct) | 0.6 s — 250k TPM, 500/day |
| `nano` | nemotron-3-nano-30b:free | 0.6 s |
| `code` | ling-3.0-flash:free | 1.0 s |
| `laguna` | laguna-xs-2.1:free (poolside) | 1.5 s |
| `north-code` | north-mini-code:free (Cohere) — a coding model | 3.5 s |
| `openrouter` | gpt-oss-20b:free | 10 s |
| `super-or` | nemotron-3-super-120b:free | 16 s |

Did not pass: `gemma-4-31b:free` via OpenRouter — **429 from Google** (the provider's limit leaks through
the intermediary, i.e. it is the same basket as gemma direct), `laguna-s-2.1:free` — returns reasoning
only, no content, and the NIM coding models (`codestral-22b`, `qwen3-coder`) — `404 Not found for
account`: they are in the list but not enabled for the account.

The order within the chains follows one rule: **free and fast first, then free and slow, then paid
(within $0.50/day), and only then local**. A slow free model in the cloud is both faster than and far
stronger than a local 7B: a 100-second flagship beats a 78-second qwen.

Latency on free NIM swings by two orders of magnitude between runs (`llama-3.1-70b` — 57 s and 0.4 s,
`mistral-nemotron` — 38 s and 175 s), so the order in the tail is approximate by design.

```
plan      -> smart-reserve-or -> ds-flash -> flash-25 -> super-or -> step -> minimax -> deep-review
             -> inkling -> glm -> plan-paid                                          (10 rungs)
reasoning -> smart-reserve-or -> ds-flash -> omni -> nano -> flash-lite -> flash-25 -> flash-3
             -> super-or -> step -> minimax -> openrouter -> inkling -> gptoss120 -> nemo-mistral
             -> llama70 -> glm -> deep-review -> plan-paid -> agent                  (19 rungs)
code      -> omni -> nano -> ds-flash -> laguna -> flash-lite -> flash-lite-31 -> north-code
             -> gemma-or -> step -> minimax -> inkling -> openrouter -> gptoss120 -> glm
             -> devstral -> code-local                                                (16 rungs)
fast      -> flash-lite -> omni -> nano -> flash-lite-31 -> gemma-or -> step -> minimax
             -> fast-local                                                             (8 rungs)
review    -> ds-flash -> smart-reserve-or -> flash-25 -> super-or -> deep-review -> minimax
             -> inkling -> glm -> plan-paid                                            (9 rungs)
```

The roles' primary models: `plan` and `reasoning` — nemotron-3-ultra on NIM, `code` — ling-3.0-flash:free,
`fast` — ministral-3b, `review` — deepseek-v4-pro via OpenRouter.

Measurements after the rebuild: `plan` 5.3 s, `reasoning` 3.4 s, `code` 1.2 s, `fast` 0.3 s, **`review`
0.8 s** (it was 103 s because of the key mistake). The local `code-local` / `fast-local` are last in the
chains.

Latency on a short request: `cloud-fast` 275 ms, `devstral` 357 ms, `bulk` 1.0 s, `openrouter` 1.9 s,
`minimax` 40 s, `glm` timed out at 60 s, local `code` 15 s.

**About the "1,000 NIM credits" that do not exist.** I had written this as fact — taken from a search
summary over forum posts where users asked for "1,000 → 5,000 credits, 40 → 200 RPM". The thread itself
says nothing about credits, NVIDIA's replies say nothing either, no official documentation with numbers
exists, and the API itself returns `HTTP 200` with **no** header about quota or credits at all. Our own
accounting refutes it too: 707 requests and 20.3M tokens through NIM since 1 July without a single
refusal. So the only confirmed limit is **40 RPM**, NIM stays primary and OpenRouter is the fallback. The
rule going forward: a limit number comes either from the provider's documentation or from our own
accounting, never from a forum.

### Two bridge bugs found by rehearsing the phone workflow

The check went through `handle()` — the same entry point a real message hits — in the order a person
actually works: configure the topic first, then create a task.

**1. `/new` wiped the topic's settings.** `bind()` overwrote the whole binding dictionary, so the tool
profile, the project list and the model tier disappeared. In the dry run: `/tools backend` saved → after
`/new` the binding said `profile None`. That means the task started on the expensive `full`. Now `bind()`
carries `tools`, `projects` and `tier` over from the old binding — these are properties of the **topic**,
not of a single conversation.

**2. `/new` could create a conversation on the wrong backend.** `handle()` did not select the topic's
backend up front, and `/new` does not call `binding()` — so whatever backend was left over from the
**previous update** in this long-lived process was used. With two topics on two backends that is a leak: a
`/new` in a legacy topic could land in Canvas. Now `handle()` and `handle_callback()` start with
`use_backend(<this topic's backend>)`.

Verified after the fix: `/backend canvas` + `/tools backend` → `/new` creates a conversation on **canvas**
with the **backend** profile (28 tools instead of ~45 in `full`), `hook_config` passed through, and
`/status`, `/cost`, `/diff`, `/pause`, `/resume`, `/stop`, `/project`, `/models`, `/list`, `/who`, `/help`
all answer. Also, `/tools` and `/tier` can now be set **before** `/new`: they used to refuse with "run
/active or /new first", which forced every start onto the expensive profile.

### Three more Mistral models that were worth adding

Checked with the same request:

| model | latency | limits | price per 1M | role |
|---|---|---|---|---|
| `codestral` (codestral-2508) | 494 ms | 625k TPM, 2.08 RPS | $0.30 / $0.90 | code — **cheaper than devstral** ($0.4/$2), so it stands ahead of it |
| `ministral8` (ministral-8b-2512) | 529 ms | 625k TPM, 3.13 RPS | $0.15 / $0.15 | the middle rung of `fast` |
| `mistral-large` (mistral-large-2512) | 1.2 s | 250k TPM, **0.07 RPS** | pricier | the tail of `plan`, because that is ~4 requests per minute |

Did not pass: `labs-leanstral-1-5-1` (5M TPM, but returns empty content) and `moonshotai/kimi-k2-instruct`
on Groq (not available for the account). Groq's `llama-3.1-8b-instant` (203 ms) and `gpt-oss-20b` (674 ms)
work, but their per-minute ceilings are small — good only for short side calls, not for the agent's steps.

### Why the tier cycle never started by itself (and what was done)

The `model-tiering` skill describes the plan → code → tests → review cycle, but its body only enters the
prompt when the message contains a keyword. Checking against real phrasings showed that **none of them
fired**:

| message | old triggers |
|---|---|
| "Look at kontrl and vicus… draw up a plan" | WILL NOT FIRE |
| "let's implement it" | WILL NOT FIRE |
| "write tests" | WILL NOT FIRE |
| "switch to code and write" | WILL NOT FIRE |

So the agent saw only the catalogue's description line and had to decide to invoke the skill on its own —
the cycle was available but not guaranteed. Fixed from both sides:

1. **195 triggers in three languages** — by phase: planning (`подумай`, `як краще`, `розберись`, `figure
   out`, `tradeoff`), code (`реаліз`, `додай`, `implement`, `refactor`, `endpoint`), fixes (`виправ`,
   `падає`, `failing`, `why`, `исправ`), tests (`тест`, `coverage`, `e2e`), review (`перевір`, `review`,
   `аудит`, `ревью`). Cyrillic roots catch every inflection, because Cyrillic is not a word boundary;
   English ones need a whole word (`add` will not fire inside `address`).
2. **The cycle itself is in the always-on context.** Four lines in `00-defaults`: the profile names, the
   three steps, and "do not finish on `code`". It costs ~120 tokens per request against a base of ~22,000,
   and it is the difference between "available" and "happening".

A skill's body is injected **once per conversation** (`state.activated_knowledge_skills`), so a broad
trigger list does not add cost at every step. Verified in a live conversation: the `model-tiering` body
and the always-on cycle are both in the prompt.

A side effect worth knowing: "hello" and "thanks" trigger nothing — and that is right.

### What exactly was carried over to legacy, and what is impossible there

Verified after all the changes: `canvas-verify` — **0 discrepancies out of 27**, both backends return
their settings with code 200.

| change | legacy | canvas |
|---|---|---|
| system suffix (2,268 B) | ✅ the same file | ✅ |
| skills, 46 files (new: `model-tiering`, `side-calls`) | ✅ source `/root/.openhands/skills` | ✅ copy kept in sync |
| disabled skills (caveman, duplicates) | ✅ | ✅ |
| condensing, the critic, subagents | ✅ | ✅ |
| **LLM profile names** | ✅ **fixed** | ✅ |
| fallback chains, limits, pre-call | ✅ shared — they live in the proxy, not the backend | ✅ |
| `hook_config` (the git ban) | ❌ **not in the legacy API** — only the prompt rule remains | ✅ |
| `gen-image` | ❌ not mounted in the legacy sandbox | ✅ |
| the workspace registry, agent profiles | ❌ a Canvas concept | ✅ |
| per-conversation project rules | ⚠️ reads **every** project's rules (36 KB) | ✅ per project |

The legacy profiles were the most dangerous discrepancy. The old names were still there — `litellm_agent`,
`litellm_reasoning`, `litellm_review`, `smart`, `paid-backup` — while the `model-tiering` skill tells the
agent to call `switch_llm plan`. So on legacy the whole plan → code → review cycle broke at the first
step. Now both backends carry the same set: `plan`, `reasoning`, `code`, `fast`, `bulk`, `review`,
`plan-paid`, `review-paid`.

Two traps in the procedure itself: creating a profile is `POST /settings/profiles/{name}` (an empty POST
to the collection returns 405), and the model has to be passed under the `llm` key, otherwise the profile
is saved as a copy of the current model from the settings.

⚠️ And one last trap, found during the final check: `max_input_tokens: 15000` on the gemma deployments
**broke the legacy server**. It refuses to work with a model whose context is smaller than 16,384, so
`GET /api/v1/settings` returned 500 and `canvas-verify` showed 25 discrepancies out of 27. The proxy
publishes these numbers to clients, so the filter's threshold cannot go below 16,384. Raised to that value
— the filtering of our ~22k steps survived — and restarted the legacy container: it caches model info at
start-up, so without a restart the error stays.

### How to review the models periodically

Providers change their line-up without warning — we already stepped on `imagen-4.0-*` ("no longer
available to new users") and `gemini-2.5-flash-lite` ("no longer available"), and new free ones appear
just as quietly. So the review does not rest on memory:

| tool | where | what it does |
|---|---|---|
| `oh-model-audit` | the model gateway (that is where the provider keys are) | asks NIM, OpenRouter, Google, Mistral and Groq what exists **right now**, compares against the snapshot `/etc/litellm/model-snapshot.json` and checks that every model in our config still exists |
| `model-audit-report` | the Proxmox host | runs the audit, writes the report to `free-llm/model-audit.md` and sends an ntfy if anything changed |
| `oh-model-bench [models]` | the agent host | the same run over the four checkable tasks we built the rating with |
| the `model-audit.timer` | the Proxmox host | every Monday at 9:00 |

What to do when the report shows changes:

1. **A model we use has disappeared** — remove it from the config. Otherwise it eats one attempt at every
   fallback (and if it is a role's primary model, every call gets slower).
2. **A new free one has appeared** — run `oh-model-bench <name>` first, and put it in a chain only at 4/4
   or 3/4; its place is decided by speed among models with the same score.
3. **Check the limits in the provider's console.** The main criterion: a TPM below ~25,000 makes a model
   unusable for an agent step, because our request weighs ~22,000 tokens. Such models go only into `cheap`
   (short side calls).
4. **Check the price against the paid table**: a $0.50 daily cap per key means a model dearer than
   ~$0.5/1M will spend it in a few dozen requests.

What is already in the backup and survives a reinstall: the proxy's `config.yaml`, `oh-model-audit`,
`oh-model-bench`, the snapshot of the benchmark results (`free-llm/model-bench-2026-08-05.txt`), the
`model-tiering` and `side-calls` skills, `gen-image`, the hooks, and `sk-run` with the traefik helper.

Groq is not polled yet: its `/v1/models` returns 403 for our key, though chat works. This shows in the
report as a "NOT POLLED" line, and that is how it should be — an explicit hole beats a silently empty
list.

### Rating the models: our own benchmark instead of somebody else's index

External indices barely help us: of our models, Artificial Analysis has only GLM-5.2 (51) and DeepSeek V4
Flash (50), and none of the rest. So we made our own run over four tasks whose answers can be checked by
machine rather than by eye:

| task | how it is checked |
|---|---|
| code | the model writes `f(arr, k)`; the function is **executed** in node and must return the right values in three cases |
| bug | a PHP fragment has one off-by-one; the answer must be **the line number alone** |
| format | strict JSON with the given keys and nothing around it |
| logic | a deterministic question with one correct one-word answer |

The tool lives at `/usr/local/bin/oh-model-bench` (it accepts model names as arguments); the run's result
is `free-llm/model-bench-2026-08-05.txt`.

| score | model | time for 4 tasks | price |
|---|---|---|---|
| 4/4 | `ministral8` | 1.4 s | $0.15/1M |
| 4/4 | `flash-lite` | 2.1 s | free, 500/day |
| 4/4 | `omni` | 4.8 s | free |
| 4/4 | `ling` | 5.9 s | free |
| 4/4 | `flash-25` | 7.1 s | free, 20/day |
| 4/4 | `super-or` | 8.3 s | free |
| 4/4 | `plan` (nemotron) | 17.5 s | free |
| 4/4 | `review` (deepseek via OR) | 35.8 s | $0.43/1M |
| 4/4 | `north-code`, `openrouter`, `reasoning` | 47–52 s | free |
| 3/4 | `fast` (ministral-3b), `codestral`, `devstral` | 1.1–2.2 s | cheap |
| 3/4 | `nano`, `ds-flash`, `laguna`, `minimax`, `gemma26` | 7–40 s | free |
| 2/4 | `step` | **200 s** | free |

What this changed in the config:

- **`fast` now starts on `flash-lite`** rather than ministral-3b: 4/4 instead of 3/4, just as fast, and
  free. The paid ministral-8b (also 4/4, 1.4 s) became the first fallback.
- **`flash-lite`, `omni` and `super-or` were moved up** in the `code`, `reasoning`, `plan` and `review`
  chains — all score 4/4 and were standing behind models with 3/4.
- **`step` was removed from every chain**: 2/4 and 200 s — worse than a local model on both counts.
- `reasoning` and `plan` stayed on nemotron even at 17–52 s: it is the only free tier without a daily
  ceiling, and a model with 500 requests a day will not survive work that runs at 9 requests a minute.

The limits of this benchmark are worth knowing: four tasks are a signal, not a full evaluation; latency on
free tiers swings several-fold; and identical 4/4 scores do not mean identical quality on hard code. For
deciding "what to make primary" it is enough; for "which model is smarter" it is not.

### The router discards an unusable model **before** sending

At first the chain learned a model was unusable from its refusal: a 22k prompt flew to gemma, came back
429, and only then did the router move up — 56 s per pass. LiteLLM has `enable_pre_call_checks` for this:
the router counts the request's tokens itself and **drops** from the list the deployments that will not
take it, before anything is sent.

To give the filter something to work with, every deployment carries the provider's real limits:

```yaml
router_settings:
  enable_pre_call_checks: true
```

| model | rpm | tpm | max_input_tokens |
|---|---|---|---|
| gemma-4-31b (`cheap`), gemma-4-26b (`gemma26`), `bulk` | 30 | 16,000 | 15,000 |
| Groq llama-3.3-70b (`cloud-fast`) | 30 | 12,000 | 11,000 |
| Mistral Medium (`mistral`) | 30 | 25,000 | 24,000 |
| Gemini Flash Lite 3.5 / 3.1 | 15 | 250,000 | — |
| Gemini 2.5 Flash / 3 Flash | 5 | 250,000 | — |
| everything on NVIDIA NIM | 40 | — | — |
| everything free on OpenRouter | 20 | — | — |

Proved by the log — the request never went to gemma at all:

```
_pre_call_checks → litellm.ContextWindowExceededError:
  "No models have context window large enough for this call"
```

Measurements after the change: a ~2k prompt → `gemma-4-31b` in 1.8 s; a ~22k prompt → `gemma-4-26b:free`
via OpenRouter in 21.3 s (it was 56.6 s).

**What the filter can decide in advance, and what it cannot.** Two things are known ahead of time: the
request's size against `max_input_tokens`, and the router's own `rpm`/`tpm` counters (it knows how much it
has sent in the last minute). What the router cannot know is the remaining **daily** quota at the
provider: only a 429 reports that. So both mechanisms stay together: what can be checked before sending is
checked, and the rest is healed by a fallback.

### Where gemma actually works (and how the chain decides)

`cheap` is the alias for side calls: gemma-4-31b direct at Google, then gemma-4-26b **direct** (its own
basket: 30 RPM, 16k TPM, 14,400 requests/day), then gemma-4-26b via OpenRouter, then flash-lite and ling.
The two direct Google baskets stand first deliberately — they are the largest by request count.

Checked how the chain reacts to different refusals:

| case | result |
|---|---|
| ~2k prompt | `gemma-4-31b-it` |
| ~5.5k prompt right after the previous one | `gemma-4-31b-it` (the sum, 7.5k, still fits in 16k) |
| ~22k prompt | both direct gemmas refuse; `gemma-4-26b:free` via OpenRouter answers |

So nobody counts the prompt's size by hand: gemma returns a 429 itself and the router climbs one rung. Via
OpenRouter the same 26B takes 22k too — because OpenRouter has its own throughput arrangement and does not
pass our key's TPM through.

**Which of our artefacts fit** (measured with `countTokens` on gemma itself):

| kontrl/vicus artefact | tokens | verdict |
|---|---|---|
| `git diff` of the working copy (32 KB) | 9,440 | ✅ a commit message is well within reach |
| `i18n/locales/uk.json` | 12,154 | ✅ one locale file at a time |
| `i18n/locales/en.json` | 10,191 | ✅ |
| the largest Vue view (`panel/map/Index`) | 11,053 | ✅ a summary or a docblock |
| the `Api/Panel/WorkTask…` controller | 10,531 | ✅ |
| the largest feature test | 4,577 | ✅ |
| `vite.config.ts` | 4,174 | ✅ |
| `CLAUDE.md` / `AGENTS.md` / the project skill | 1,635 / 443 / 1,389 | ✅ |
| `shared-map.md` | 2,366 | ✅ |
| the largest controller, `DApi/V1/Main…` | 25,151 | ❌ the router raises it to `flash-lite` |
| `_ide_helper.php` | 86,414 | ❌ `flash-lite` |

In practice this means: a commit message from the current diff, a summary or docblock for one file, a
check of one locale for missing keys, extracting TODOs, a draft changelog entry, a branch name, a rewritten
paragraph of documentation — all of these should go to `cheap` rather than through the conversation's
context. Two locales at once (22k together) — no longer; one after the other.

### Image generation

We have **no** free option at all, and that is measured rather than assumed:

| route | what it answers |
|---|---|
| Google Imagen 4 (fast / generate / ultra) | `404 NOT_FOUND: no longer available to new users` — even though AI Studio shows 25 requests/day |
| Google `gemini-*-image` (7 models) | `429 RESOURCE_EXHAUSTED` on all of them, nano-banana included |
| NIM `google/diffusiongemma-26b-a4b-it` | answers with a "tool call" as text (`{"action": "dalle.text2im"…`); returns no image |
| OpenRouter | works, but **paid**: every image model there has a non-zero price |
| LiteLLM as an intermediary for images | `Invalid response object` — it cannot parse OpenRouter's reply containing a picture |

So there is one route: a **direct OpenRouter call**, wrapped in the `gen-image` command, which is mounted
into the agent's container while the key lives in the container's environment and never reaches a
conversation.

```bash
gen-image "flat vector icon: teal circle with a white checkmark, white background" icon.png
gen-image --model pro "product shot of a teal enamel mug on concrete" mug.png
```

Measured: **$0.0336 per image** (gemini-3.1-flash-lite-image, 32,486 B of output), i.e. ~15 images within
the $0.50 daily cap. `--model flash` costs more, `--model pro` several times more.

**A local option is possible, but not free in time.** The model gateway has an AMD Barcelo iGPU passed
through (`/dev/dri/card0`, `renderD128`), 4 cores, 16 GB RAM; ollama there holds text models only (it does
not generate images at all). The realistic path is `stable-diffusion.cpp` with SDXL-Turbo: on such a CPU
that is tens of seconds to a few minutes per picture, plus 4–6 GB of models on disk, and the integrated
Vega is poorly supported through ROCm (Vulkan or plain CPU is more likely). So local only makes sense as
an unlimited reserve when volume matters more than speed. Not installed — the owner's call.

### The full table: free models

Latency measured on the same short request (`max_tokens` 400–600), 2026-08-05. "Class" is an estimate from
the model's size and purpose, not from an index: we have no verified quality index.

| service | model (alias) | class | latency | RPM | per day | per month | what for |
|---|---|---|---|---|---|---|---|
| NVIDIA NIM | nemotron-3-ultra-550b (`reasoning`, `plan`) | flagship | 0.7–5 s | 40 (per account) | undocumented | undocumented | planning and the main work |
| NIM | **deepseek-v4-flash** (`ds-flash`) | strong | 4.7 s | 40 | — | — | code, review, the first free fallback |
| NIM | step-3.7-flash (`step`) | mid | 0.4–8.7 s | 40 | — | — | a deep fallback |
| NIM | minimax-m3 (`minimax`) | mid | 9–40 s | 40 | — | — | the tail of the chains |
| NIM | inkling (`inkling`) | mid | 5–11 s | 40 | — | — | the tail of the chains |
| NIM | gpt-oss-120b (`gptoss120`) | strong | 8–67 s | 40 | — | — | the tail of the chains |
| NIM | llama-3.1-70b (`llama70`) | strong | 0.4–57 s | 40 | — | — | the tail of the chains |
| NIM | mistral-nemotron (`nemo-mistral`) | strong | 38–175 s | 40 | — | — | the tail of the chains |
| NIM | glm-5.2 (`glm`) | strong | 150 s | 40 | — | — | the deepest free rung |
| NIM | deepseek-v4-pro (`deep-review`) | flagship | **100 s** | 40 | — | — | the tail: flagship quality when the faster ones do not answer |
| NIM | kimi-k2.6, codestral-22b, qwen3-coder | — | — | — | — | — | **404 for our account** |
| Mistral (credit) | ministral-3b (`fast`) | small | 0.3 s | 12.5 RPS | 1.3M TPM | **$10 of credit** | small mechanical steps |
| Mistral (credit) | devstral-2 (`devstral`) | coding | 0.4 s | 0.83 RPS | 1M TPM | the same credit | difficult code |
| OpenRouter free | ling-3.0-flash (`code`) | mid | 1.0 s | 20 | ~1,000 per model | — | writing code |
| OpenRouter free | nemotron-3-nano-omni-30b (`omni`) | small | 0.5 s | 20 | ~1,000 | — | mechanical steps |
| OpenRouter free | nemotron-3-nano-30b (`nano`) | small | 0.6 s | 20 | ~1,000 | — | mechanical steps |
| OpenRouter free | nemotron-3-ultra-550b (`smart-reserve-or`) | flagship | 2.9 s | 20 | ~1,000 | — | a mirror of NIM for planning |
| OpenRouter free | laguna-xs-2.1 (`laguna`) | small | 1.5 s | 20 | ~1,000 | — | code, a fallback |
| OpenRouter free | north-mini-code (`north-code`) | coding | 3.5 s | 20 | ~1,000 | — | code and code review |
| OpenRouter free | gpt-oss-20b (`openrouter`) | mid | 10 s | 20 | ~1,000 | — | a deep fallback |
| OpenRouter free | nemotron-3-super-120b (`super-or`) | strong | 16 s | 20 | ~1,000 | — | a deep fallback |
| OpenRouter free | gemma-4-26b (`gemma-or`) | small | 0.4 s | 20 | ~1,000 | — | light text |
| Google | gemini-3.5-flash-lite (`flash-lite`) | mid | 0.6 s | 15 | **500** | — | the universal fallback, 250k TPM |
| Google | gemini-3.1-flash-lite (`flash-lite-31`) | mid | 0.6–2.1 s | 15 | **500** | — | a second basket of the same class |
| Google | gemini-2.5-flash (`flash-25`) | mid | 0.8–1.4 s | 5 | 20 | — | rare, but 250k TPM |
| Google | gemini-3-flash-preview (`flash-3`) | mid | 1.0–2.1 s | 5 | 20 | — | the same |
| Google | gemma-4-31b / gemma-4-26b | small | 0.4 s | 30 | **14,400** (two separate baskets) | — | **short requests only** (<16k), 16k TPM |
| Google | gemini-3.5 / 3.6 flash | mid | — | 5 | 20 | — | emergencies |
| Google | gemini-2.0-*, 2.5-pro, 3.x-pro | — | — | 0 | 0 | — | unavailable: quota 0 or withdrawn |
| Groq | llama-3.3-70b (`cloud-fast`) | strong | 0.3 s | 30 | 1,000 req. / **100k tokens** | — | **not suitable**: 12k TPM |
| Groq | whisper-large-v3-turbo (`transcribe`) | — | — | 20 | 2,000 | — | speech recognition |
| local (ollama) | qwen2.5-coder 7B (`code-local`) | small | 15–78 s | — | unlimited | unlimited | the last offline reserve |
| local | qwen3 4B / 8B (`fast-local`, `agent`) | small | 15+ s | — | unlimited | unlimited | the last offline reserve |

**TPM means tokens per minute, not requests.** Verified through the Gemini API at our real sizes:

| request | gemma-4-31b | gemma-4-26b | gemini-3.5-flash-lite |
|---|---|---|---|
| 8,008 tokens | ✅ accepted | ✅ accepted | ✅ accepted |
| 16,508 tokens | ❌ 429 RESOURCE_EXHAUSTED | ❌ 429 | ✅ accepted |

So one full step of ours (~22k) is larger than gemma's entire per-minute quota (16k), and 14,400 requests a
day are unreachable for such requests — the refusal comes on the very first one. But **up to ~16k gemma
works**, and there the allowance is plentiful: short summaries, titles, commit messages, one-line
transformations. 31B and 26B are two separate baskets of 14.4k each. The same goes for Groq (12k TPM):
usable for short calls, not for an agent step.

Antigravity from the AI Studio table (60 RPM, 100k TPM, 100/day) **cannot be called** through the API:
`models/antigravity is not found` — it is a model for their own application, not for the Gemini API.

### The full table: paid (Mistral is free within $10/month), under $0.50 a day

The per-request price is computed at our real size: ~25,000 input + ~2,000 output tokens.

| model | service | price per 1M (in/out) | price per request | requests within $0.50/day | what for |
|---|---|---|---|---|---|
| ministral-3b (`fast`) | Mistral | $0.10 / $0.10 | $0.0027 | ~185 | small mechanical steps |
| gpt-5.6-luna-pro (`plan-paid`) | OpenRouter | $0.10 / $0.60 | $0.0037 | ~135 | planning, 1.05M context |
| deepseek-v3.2 | OpenRouter | $0.27 / $0.40 | $0.0075 | ~66 | mid-range review/planning |
| codestral | Mistral | $0.30 / $0.90 | $0.0093 | ~54 | an alternative for code |
| gpt-5.1-codex-mini | OpenRouter | $0.25 / $2.00 | $0.0103 | ~48 | code |
| **deepseek-v4-pro (`review`)** | OpenRouter | $0.435 / $0.87 | $0.0126 | ~40 | **review — the current primary** |
| devstral-2 (`devstral`) | Mistral | $0.40 / $2.00 | $0.0140 | ~35 | difficult code |
| claude-sonnet-5 (`reasoning-paid`) | OpenRouter | $2.00 / $10.00 | $0.0700 | ~7 | the last argument in a judgement |

The limit is not set in words: the agents' keys (`openhands-gui`, `studio-bridge`, `openhands-profiles`)
carry `max_budget=0.5` with `budget_duration=1d`. Free models cost nothing, so the daily cap only bites
the paid tiers — when it is exhausted, paid calls start failing and the router walks down to the free
rungs by itself. The `premium-tier` key additionally has its own lifetime cap of $9.

⚠️ A trap I stepped on while setting this cap: LiteLLM counts a key's **entire accumulated** spend against
a new limit. `openhands-gui` had $1.83 of history, and the key was blocked immediately **even for free**
models ("Budget has been exceeded! Current cost: 1.83, Max budget: 0.5"). The cure is `POST /key/update`
with `spend: 0` alongside the cap — i.e. a daily limit has to be set together with zeroing the window.

Mistral separately: there is **$10 a month** of free credit there ($2.19 spent). $0.50/day × 30 = $15, so
if the whole daily cap went to Mistral models the monthly credit would not cover it. The practical guide is
to keep Mistral under ~$0.30/day and give the rest of the daily cap to OpenRouter.

### The GUI equivalent of `/tools` is agent profiles

In Telegram the tool set is chosen by `/tools`; in Canvas the same job belongs to an **agent profile**, and
it is much broader than it looks: `tools`, `mcp_server_refs`, `condenser`, `verification`,
`enable_sub_agents`, `system_message_suffix`, `disabled_skills`. The profile is chosen when a conversation
is created in the UI.

The trap: the stock `default` profile **did not have our tuning** — the critic disabled, condensing by
event count (240) instead of tokens, subagents off. So a conversation from the GUI could run without
everything configured in `/api/settings`.

`canvas-agent-profiles` creates four profiles that mirror the settings completely and differ only in what
they can reach:

| profile | tools | MCP |
|---|---|---|
| `default` | + browser, + task-tools | serverkit, context7, websearch |
| `frontend` | + browser | context7, websearch |
| `backend` | no browser | serverkit, websearch |
| `lite` | terminal + file_editor | — |

### ServerKit raises a server for a new directory on its own

The channel used to know only `kontrl` and `vicus`, so "make me a server for this project" was manual
work. Now `sk-run` has `new-app <name> [php|static]`, `remove-app`, `php-cli` and `logs`, and the MCP has
`create_app`, `remove_app`, `run_php`, `app_logs`. The agent creates the stack itself and gets the domain
`http://<name>.now`.

What `new-app` does: validates the name (`[a-z][a-z0-9-]{1,20}`), refuses an existing stack and refuses
`kontrl`/`vicus`, requires the directory to exist in the projects root, writes a `docker-compose.yml`
(php:8.3-cli with the built-in server, or nginx:alpine, **without** `restart:` — this is a dev server),
places a `.sk-managed` marker and brings the stack up. The verbs on existing applications are allowed for
`kontrl`, `vicus` and stacks carrying that marker — so the sandbox can run its own scripts, and nothing new
was opened for the two real applications (`php-cli kontrl …` → `DENIED`).

⚠️ The main trap: **this Traefik only works with the file provider** (`--providers.file.filename`); there
is no docker provider. Labels on a container route nothing — an entry in
`/opt/stacks/traefik/dynamic.yml` is required. So `new-app` calls `sk-traefik-route.py add`, which adds a
router `Host(\`<name>.now\`)` and a service at `http://<name>-app-1:80`; `remove-app` removes both. The
file is watched live, no restart needed. DNS is already in place: `address=/.now/192.168.1.247`.

Verified end to end: `new-app sandbox-demo php` → `http://sandbox-demo.now` served a page, `php-cli
sandbox-demo check.php` → `cli ok: 8.3.33`, `remove-app` removed the stack and the route and left the
directory; `new-app kontrl`, `php-cli kontrl`, `new-app ../evil` — all `DENIED`.

### A new project is visible immediately: the whole root is mounted

Canvas used to mount five named directories (`kontrl`, `libs`, `vicus`, `components`, `free-llm`), so a
project created **during a conversation** was invisible to the agent — it took a compose edit and a
restart. Now the entire root is mounted: `- /mnt/mega:/workspace` and `- /mnt/mega:/projects`. The
directory name matches the one ServerKit knows on the app host, so `create_app` raises a server without any
path translation.

The orientation file moved from a bind mount to an ordinary `AGENTS.md` **at the root of the tree** (a
nested bind would have created the file inside the synced directory anyway). It now describes the tree for
Claude Code on the PC as well. Legacy stayed on the five mounts: it reads the rules of the whole tree, and
every new directory there would add context to every request.

### Wildcard DNS for `.now`

`kontrl.now` and `vicus.now` were entered by hand in pihole, while the wildcard existed only in dnsmasq on
the app host — and that was published nowhere. So a new domain resolved neither for the agent nor from the
PC: during the run the agent had to go through `curl -H "Host: demo-lab.now" http://192.168.1.247`, and the
browser tool cannot do that.

Fixed in pihole v6 through `dnsmasq_lines` in `/etc/pihole/pihole.toml` (`/etc/dnsmasq.d` is not read
there while `etc_dnsmasq_d = false`):

```toml
  dnsmasq_lines = [
    "server=/home.local/192.168.1.152",
    "address=/now/192.168.1.247"
  ]
```

Now any `<name>.now` resolves both inside the agent's container and on the PC; external names are
untouched. Verified: `curl http://demo-lab.now/` from the Canvas container returned a PHP page, and
`…/dist/` returned the vite build.

### A shake-out run of the tools on a live mini-project

One agent, 28 steps, directory `/workspace/project/shakeout`:

| step | tool | result |
|---|---|---|
| creating 5 files | `file_editor` | ok |
| `npm install` + `npm test` | `terminal` | **3 tests passed** (vitest 1.6.1) |
| `npm run build` | `terminal` | vite 5.4.21, 4 modules, 68 ms |
| the page in a browser | `browser_navigate` + `get_content` | read **`sum(2, 3) = 5`** |
| the PHP path | `serverkit_run_phpunit` | `exit_code 0` on kontrl |

One rough edge: the first two browser calls to `127.0.0.1:4173` fell into the **300 s timeout** — vite had
taken a different port, and the browser tool waits out the whole timeout on a port with no listener
instead of failing fast. On `localhost:4175` everything went through. Worth remembering: if the browser
"hangs", the first thing to check is whether the port has a listener.

### The second run: a project from scratch plus its own server

The same format, but the full cycle this time — the agent creates the project, gets a domain for it and
checks two pages, one through PHP and one from the npm build:

| step | tool | result |
|---|---|---|
| directory `/workspace/demo-lab` + 5 files | `file_editor` | ok (the new directory is visible without compose edits) |
| `npm install`, `npm run build` | `terminal` | 11 packages; vite: 3 modules, 92 ms, output to `../dist` |
| a server for the project | `serverkit_create_app` | **`http://demo-lab.now`**, the container came up |
| the PHP page | browser / curl | `#out` = **`PHP 8.3.33 ok`** |
| the npm build | browser / curl | `#out` = **`npm build ok: 42`** |
| CLI | `serverkit_run_php` | `PHP_VERSION: 8.3.33`, `6 * 7 = 42` |
| clean-up | `serverkit_remove_app` | the stack and the route removed, the directory left |

This is exactly where it turned out that `.now` had no wildcard: the agent reached the pages through a
`Host:` header and said so honestly. After the DNS fix the same domain opens by name. I removed the test
directory `demo-lab` (20 MB).

### How a skill is activated at all

Read in the SDK's code (`openhands/sdk/skills/skill.py`, `context/agent_context.py`) and confirmed in a
live conversation, because this is the knowledge we kept re-deriving.

Four different mechanisms, depending on the front matter:

| what is in the front matter | when the skill's body enters the prompt |
|---|---|
| `triggers: [...]` | when the keyword is in the **user's message** — the body is appended to that same message |
| nothing (AgentSkills format, `SKILL.md`) | never automatically: the context holds only the name + description, and the agent must call `invoke_skill(name=…)` |
| nothing (legacy format) | always, in full, inside `<REPO_CONTEXT>` — this is how `00-defaults` works |
| `paths: [...]` | when the agent touches a file matching the pattern; such a skill is **not shown** in the catalogue and cannot be invoked by name (the SDK sets `disable_model_invocation` itself) |

Matching: the current message's text is lower-cased and each keyword is searched as a whole word through
`(?<![a-z0-9])keyword(?![a-z0-9])`. The body is appended **once per conversation** — the names of skills
that already fired live in `state.activated_knowledge_skills` and are skipped afterwards.

Verified in live conversations:

| message | what happened |
|---|---|
| "Write a **commit message** for the current changes" | the body of the `side-calls` skill appeared in a `MessageEvent` from `source: user` — i.e. appended to the message |
| "Describe in two sentences what you can help with" | no body in the prompt; it appears only in `ConversationStateUpdateEvent`, i.e. in the state snapshot, not in the request. Input 11,759 tokens against 109,157 in the first case |

⚠️ **Word boundaries only work for Latin script.** Verified: `git` does not fire on `github`, and
`commit message` does not fire on `commit-message`. But for Cyrillic triggers the lookarounds check ASCII
only, so:

| trigger | text | fired |
|---|---|---|
| `підсумок` | "дай підсумок файлу" | yes |
| `підсумок` | "дай підсумки по файлах" | **no** (a different word) |
| `заголовок` | "зміни заголовки сторінок" | **no** |
| `картинка` | "згенеруй картинками" | **yes** (Cyrillic is not a boundary) |

The practical conclusion for our skills: Cyrillic triggers are best written as a stem without an ending
where that is safe (`картинк` fires on both "картинки" and "картинками"), and exact forms should not be
relied on. And in any case a skill's description has to stand on its own — when the trigger misses, the
description in the catalogue is all the agent sees.

### Two ways to lose a project's skills silently

Both were found before moving to Canvas for real work, and neither produced any error in the conversation
— there were simply fewer skills than there should have been.

1. **Permissions.** The Canvas container runs as `uid=10001(openhands)`, and the new skill directories
   arrived with mode `drwx------` (root). The agent did not see them. Fixed with `chmod -R a+rX` on
   `.agents` in both projects; `free-llm/keys.md` deliberately stays `600`.
2. **Front matter.** One unquoted trigger — `409` in `vicus-decisions` — is read by YAML as a number, the
   validator demands a string, and the loader discards the project's **entire** skill catalogue:
   `Failed to load project skills from /workspace/vicus/.agents/skills`. So because of one character vicus
   had none of its own skills.

   The same place revealed that `paths:` together with `triggers:` means "the triggers are ignored" —
   `frontend-build` and `laravel-stack` were path-triggered even though they were written to be invoked by
   words. `paths:` removed.

Hence `oh-skills-lint` (step 4d in `oh-apply-config`): it checks every `SKILL.md` — the global ones, the
Canvas copy and the project ones — for numbers in `triggers:` and for a `paths:`/`triggers:` conflict.

The check that the skills arrived is not the name in the text of `CLAUDE.md` but the entry in the
`<SKILLS>` block:

```
kontrl  skills 11 | own: kontrl-decisions, kontrl-practices | SKILLS 3072 B
vicus   skills 11 | own: vicus-decisions,  vicus-practices  | SKILLS 2628 B
```

### The bridge's project list is no longer hardcoded

There were two lists — `PROJECTS` and `PROJECT_DIRS` — and both fell behind after the move: they still had
`@foundation` and `php-foundation` at the top level, so `/project @foundation` bound a path that does not
exist. The list now comes from `GET /api/file/search_subdirs`: the top level of `/workspace` plus one
level inside the container directories (`libs`, `components`). That gives 17 projects, among them every
`components/*` and `libs/*`, so any sub-package can be worked on:

```
/project components/vue-block-builder      # working directory /workspace/components/vue-block-builder
```

A `limit` above 100 makes this endpoint return 500 — so the request is paged. The fallback static list
stayed for the legacy backend, which has no such endpoint.

Verified in a live conversation: working directory `/workspace/components/vue-block-builder`,
`hook_config` in the conversation's state, and the agent read `package.json` and named the package
correctly.

### The bridge's code is baked into the image

The `Dockerfile` does `COPY bridge.py .`, so `docker compose restart` does **not** pick up an edit — three
patches in one day were inactive for exactly this reason, and it only surfaced when a hook failed to fire
in a live test. The file is now mounted as well (`- ./bridge.py:/app/bridge.py:ro`), so a restart is
enough; the `COPY` stayed so that the image is self-contained.

### Why legacy costs more than Canvas on the same task

Canvas creates a conversation with `workspace.working_dir` pointing at a specific project, so
`REPO_CONTEXT` is the `CLAUDE.md` + `AGENTS.md` of **one** project (11.5 KB). Legacy has a single global
`OH_SANDBOX_SPEC_SPECS_0_WORKING_DIR=/workspace`, so every conversation reads the rules of **all**
projects: 36,338 B plus 7,904 B of skill descriptions. For cross-project work that is exactly what is
needed; for work inside one project it is an overpayment of about 7k tokens per request.

The cure is a per-project sandbox spec: `POST /api/v1/sandboxes?sandbox_spec_id=…`, then the `sandbox_id`
in `POST /api/v1/app-conversations`. That is, a separate tag of the same image with its own `working_dir`
per project. Not done — it changes the behaviour of a live backend, and Canvas does this out of the box.

## The shared-code map

"If I change this package, what else breaks" has its answer in a file rather than in somebody's head:

```
/workspace/free-llm-studio/shared-map.md              # for the agent
<PROJECTS_ROOT>/free-llm/shared-map.md         # on the host, synced to the mirror
```

The file is **generated** and never edited by hand. `shared-map-gen` takes its facts from the projects
themselves, so a new project appears in the map on its own:

| source | what it gives |
|---|---|
| `composer.json` | `path` repositories and local `require`s |
| `package.json` | dependencies on `file:` / `link:` / `workspace:` and the names of local packages |
| `vite.config.*`, `webpack.mix.js` | aliases to neighbouring directories — the **only** way one of our apps wires in the shared layer |
| imports by a package's declared name | how a package inside the shared directory wraps another |

A node is any directory with a manifest one or two levels deep, so `@foundation/app-widgets` and
`components/vue-edit-form-inputs` are nodes too. The graph is walked transitively: a change in a leaf
shows the applications that reach it through a wrapper, with the chain displayed. Currently 17 nodes,
3 applications, 2.2 s to generate.

Running it:

```bash
shared-map-gen                          # by hand
systemctl list-timers shared-map.timer  # daily at 04:05, before stacks-backup at 04:10
oh-apply-config                         # step 8 generates the map as well
```

### Why this is not a skill

A skill listing the projects goes stale silently and reads as truth. So `cross-project-work` keeps
**only the rules** (one conversation per shared-code change, check every consumer, do not quote unverified
paths), and the facts live in the map. Plus two layers so the rule is not missed:

1. four lines in `00-defaults.md` — always in context (~60 tokens), regardless of phrasing;
2. 30 triggers on the skill itself, including "uses", "impact", "who else" — because that is how people
   ask, not "dependencies". The trigger table is duplicated in `oh-apply-config`, or the next apply would
   trim it.

Measured on the question "who uses vue-image-crop": without the map — 25 calls and 1,084,656 input
tokens; with it — 3 calls and 43,323.

## The planned move of the libraries into `libs/`

The shared PHP and frontend layers used to sit at the root next to the applications, although they are
libraries, not projects. The decision was to move them into `libs/` **at the moment their private
repositories were created**, so that the path and the URL changed once, and both applications' builds and
tests ran once.

Not into `components/`: that directory exists for published packages without licensing constraints
(three of them already face a public GitHub), while the frontend shared layer is private precisely
because of `theme-core`, which wraps a paid template. Putting them together would erase that boundary.

Until the move nothing was blocked: the map classifies nodes by itself (application / internal library /
published package), so "is this a project or a library" was no longer a question.

### The checklist for moving day

1. Pause the mirror sync for both directories and take a backup (they are small).
2. `mkdir libs && mv @foundation php-foundation libs/`.
3. Aliases in the build configs: 6 entries in each application's vite config,
   `../@foundation/...` → `../libs/@foundation/...`.
4. `composer.json` in both applications: the path repository `../php-foundation` →
   `../libs/php-foundation`.
5. `grep -rn -- '\.\./@foundation\|\.\./php-foundation'` across both applications — to catch what lives
   outside the configs (scss, js, docs). A missed reference only shows up at build time.
6. `SANDBOX_VOLUMES` in the unit: two mounts become one `<PROJECTS_ROOT>/libs:/workspace/libs:rw`, plus
   the shadow-git paths.
7. Recreate the two mirror syncs on the new paths (a mass move in the cloud — the riskiest step).
8. `shared-map-gen` (it walks three levels, so the nested `libs/@foundation/app-widgets` is picked up by
   itself), then `oh-verify-infra`.
9. Build **both** applications and run their tests separately.
10. Fix the paths in the `project-selection` skill and in the projects' own `AGENTS.md`/`CLAUDE.md`.

## Agent Canvas (the agent host)

Canvas is the successor of what we call "the server": `agent-canvas` runs its stack, while `openhands
serve` (our current GUI on 3000) is called **legacy** in their documentation. It runs in parallel; legacy
is not switched off.

```
stack:     /opt/stacks/agent-canvas/compose.yaml  (+ .env, mode 600)
state:     /root/.openhands-canvas                (ITS OWN, not /root/.openhands)
image:     ghcr.io/openhands/agent-canvas:latest  (1.72 GB, agent-server 1.39.1)
access:    http://canvas.local  through Traefik   (port 8000 on 127.0.0.1 only)
projects:  /projects/{kontrl,vicus,php-foundation,@foundation,components,free-llm}
```

Inside the container there are three services: agent-server on 18000, automation on 18001, and a single
entrance on 8000 that routes `/api/automation/*` → automation, `/api/*` → agent-server, and everything
else → the UI (base path `/canvas`). So one published port serves both the interface and the API.

### Why the port is closed and access goes through the proxy

With `-p 8000:8000` the agent-server served `/api/settings` and `/api/conversations/search` to **any
machine on the network without a key** — with kontrl and vicus mounted read-write. Verified from the PC
before it was closed. The reason: the container's ingress adds the session key to proxied requests
itself, so the frontend does not send one — the published port is unauthenticated by construction and
intended for localhost only. Hence `127.0.0.1:8000` for scripts on the host, and network access through
Traefik (`canvas.local`, the `proxy_default` network, the container by name).

**A route in the proxy is not authorisation.** `canvas.local` is as open from the LAN as
`openhands.local`. There is a place for a basic-auth middleware — not added, because it changes how the
browser gets in.

Separately: **legacy on 3000 is open on the LAN too** (verified — 200 from the PC). The cure is the same:
`-p 127.0.0.1:3000:3000` in the unit plus a route in Traefik.

### What is configured (carried over from legacy, not typed by hand)

`PATCH /api/settings` with the same `*_diff` wrappers as legacy:

| what | value |
|---|---|
| model | `litellm_proxy/reasoning` @ `http://192.168.1.162:4000` |
| MCP | serverkit, context7, websearch |
| condensing | `max_tokens 100000`, `max_size 200`, `keep_first 24` |
| the critic | enabled, threshold 0.6, 3 iterations, `litellm_proxy/review` |
| skills | our 18 + `00-defaults`, copied into `/root/.openhands-canvas/skills` |
| skill flags | `load_user_skills` / `load_project_skills` / `load_public_skills` = true |
| the language rule | `system_message_suffix` from legacy |

The trap is the same as on legacy: `load_*_skills` default to **false**, and without them the copied
skills are not loaded.

### The main difference that makes life simpler

The working directory is set **per conversation**:
`workspace: {kind: LocalWorkspace, working_dir: /projects/kontrl}`. So the whole story with sandbox specs,
`/workspace/project` and an empty draft is unnecessary here by construction. Verified: `pwd` returned
`/projects/kontrl`, and the agent read that project's `AGENTS.md` by itself.

Creating a conversation requires one of `agent` / `agent_settings` / `agent_profile_id`, otherwise 422.
The LLM key is passed as a Fernet token: `GET /api/settings` with the header `X-Expose-Secrets:
encrypted`, then `secrets_encrypted: true` in the request — the plain key never passes through the client.
Going through `agent_profile_id` is simpler, but a profile forbids `tools`, and the conversation is left
without any.

### The bridge works with both backends

`OH_FLAVOUR` is chosen when the container is created:

```
OH_FLAVOUR=app     (default)  legacy: /api/v1/app-conversations, sandboxes
OH_FLAVOUR=canvas            Canvas: /api, conversations directly
   + OH_BASE_URL=http://agent-canvas:8000
   + OH_SESSION_KEY=<LOCAL_BACKEND_API_KEY from the canvas stack>
   + CANVAS_PROJECT_ROOT=/projects
   + the container on the proxy_default network
```

Little had to be rewritten: the bridge already spoke the agent-server dialect when reading sandbox events,
and `sb_get` builds `base + "/api/conversations" + path` — which is exactly the Canvas API. So Canvas is
modelled as **one synthetic sandbox**, and everything that worked with sandboxes works unchanged.
Explicitly branched: the API root and the key header, the conversation-list path (plural in Canvas),
sending a message (`POST /conversations/{id}/events` with `run:true`), the event-search path, creating a
conversation, and switching the model (`switch_llm` takes a full LLM object rather than a profile name).

A pleasant consequence: a topic's `/project` binding in Canvas becomes the new conversation's **real
working directory** rather than a line of text in front of the message.

Verified with a separate temporary container, without stopping the working one: 25 tiers from LiteLLM,
events read, `events_target` returns the id unchanged. The working bridge stays on `app` until you say to
switch.

### Where the stacks' secrets actually live

`stacks-backup` copies each stack's contents with a `for f in "$SRC/$name"/*` loop, and that glob **does
not see hidden files**. So no `.env` ever reached the backup on MEGA — the bot token, the LiteLLM key and
the Canvas keys existed in a single copy. Found on 2026-08-05, when the new Canvas stack appeared in the
backup without its `.env`.

Fixed not by adding them to MEGA (we do not want secrets there — the same rule as for the projects'
`.env`) but by extending `env-backup`: it now versions `/opt/stacks/*/.env` as well, into
`/root/env-backups/stacks-<name>/`, the last 20 versions, only when the contents change.

This stays a **local** backup, deliberately: all these secrets are reproducible —

| secret | how to reproduce it |
|---|---|
| `TG_BOT_TOKEN` | BotFather, `/token` for the existing bot |
| `LITELLM_KEY` | a new virtual key in LiteLLM (`/key/generate`) |
| `LOCAL_BACKEND_API_KEY`, `OH_SECRET_KEY` | `openssl rand -hex 32`, but `OH_SECRET_KEY` will lose access to already-saved Canvas settings — they will have to be entered again |
| the serverkit passwords | they sit right in `compose.yaml`, so the backup has them |

So losing the host means re-issuing keys, not losing data. What genuinely needs keeping is
`/root/env-backups` together with the host itself, or separately if an encrypted channel ever appears.

### Whether everything was carried over from legacy — and where that is visible

One command:

```bash
canvas-verify          # compares legacy ↔ Canvas settings, line by line
oh-verify-infra        # the same block at the end of the general check
```

As of 2026-08-05: **0 discrepancies out of 27**. Checked: the model and base_url, the MCP set, every
condensing and critic field, the tool set, subagents, the skill-loading flags, the language rule, the list
of disabled skills, the iteration limit, the security analyzer, the confirmation mode, the number of
skills on disk, and the number of subagents the bridge is able to pass.

What the first comparison found (and what closed it):

| discrepancy | what it was | how it was closed |
|---|---|---|
| `tools` | empty in Canvas — tools were injected only in the test request | 5 sets written into the settings |
| `enable_sub_agents` | false | true |
| `disabled_skills` | an empty list | all 41 carried over (gitlab, bitbucket, azure-devops and so on) |
| `load_public_skills` | I enabled it, legacy has false | aligned to false — 56 public skills cost tokens in every request |
| subagents | 0 against 7 | passed through `agent_definitions` (see below) |

Two lines stayed **informational**, because they are not discrepancies: `load_user_skills` is false on
legacy, but that agent-server reads `~/.openhands/skills` by itself anyway, while Canvas is told
explicitly; and the flag for the presence of an LLM key, which legacy simply does not return (it masks
it).

### Subagents: why not by mounting

On legacy, seven markdown files are mounted over the SDK's presets directory inside the container. The
Canvas container has no SDK python package at all — the agent-server there is compiled — so there is
nowhere to mount. The supported path is `StartConversationRequest.agent_definitions`, and the API itself
says "agent definitions from the client's registry … so that task tools can see user-registered
subagents". The client is our bridge: it parses those same files and adds them to every conversation it
creates.

Two bugs this exposed:

- my front-matter parser lost the `tools` list: in `out[key], listing = [], out.setdefault(key, [])` the
  right-hand side is evaluated first, so `setdefault` inserted one list while the assignment replaced it
  with another — every `append` went nowhere;
- in the files, the `model` field named **legacy profiles** (`smart`, `litellm_agent`, `litellm_review`),
  while `AgentDefinition.model` expects a model id or `inherit`. The profiles were normalised into what
  they expand to: `smart → litellm_proxy/plan`, `litellm_agent → litellm_proxy/bulk`,
  `litellm_review → litellm_proxy/review`. That layer of indirection is gone, and the files are now
  unambiguous for both backends.

### What was deliberately NOT carried over

| what | why |
|---|---|
| conversation history | different products, different storage; there is nothing to move it with |
| named LLM profiles (`litellm_reasoning`, `smart`, `paid-backup`…) | in Canvas the model is switched at the conversation level (`switch_llm`), and the bridge's `/tier` maps straight onto LiteLLM aliases. The profiles were a redundant layer — and it is exactly what corrupted `model:` in the subagents |
| `oh-apply-config` step 7 (the sandbox spec, `working_dir`, the git block) | in Canvas the working directory is set per conversation — these problems do not exist |
| `oh-sandbox-reap`, `oh-pending-flush` | both are about sandboxes, which Canvas does not have |

### What is still left to do

- **Notifications for Canvas.** `oh-conversation-monitor` (ntfy + Telegram when a conversation falls
  asleep or fails) works only with the app server and its sandboxes. If the bridge switches to Canvas,
  those messages disappear.
- **Automations.** Canvas has a separate automations backend on 18001 — untouched.
- **Basic auth** on `canvas.local` and `openhands.local`: a route in the proxy is not authorisation, and
  legacy on 3000 is additionally open on the LAN directly.
- **Skills — a single source.** Canvas keeps a copy in `/root/.openhands-canvas/skills`. To stop it going
  stale after a trigger edit, `oh-apply-config` (step 9) syncs it from `/root/.openhands/skills`.

### The bridge holds both backends at once (decision of 2026-08-05)

Canvas is still being evaluated, so work has to run in both agents. A Telegram token allows only one
`getUpdates` consumer, so two containers would mean a second bot — the choice therefore moved **inside**:
every topic remembers its own backend.

```
/backend            show the topic's backend and both addresses
/backend canvas     raise new conversations in this topic in Canvas
/backend app        the same for legacy
```

An existing conversation stays where it was created: `backend` is written into the topic's binding at
`bind()`. Topics without that field behave as `app`, so nothing changed for already-configured chats.

Three things it was important not to miss here:

- **The cache is keyed by backend.** Both answer with identical structures, so a stale answer from one
  would quietly stand in for the other. The keys are now `app:…` and `canvas:…` — verified: `app:app:5`
  and `canvas:app:5` live separately.
- **The backend is selected in `binding()`.** That is the single accessor every command passes through, so
  a topic physically cannot be read from one backend and written to another.
- **The polling loop switches backend on every binding**, because one loop covers both.

The addressing differs deliberately: legacy over the LAN (`http://192.168.1.232:3000`), Canvas only
through the proxy network by container name (`http://agent-canvas:8000`), because its port is closed to
the outside. The bridge takes the session key from the Canvas stack, so the two places cannot drift apart.

Container variables: `OH_BASE_URL`, `CANVAS_URL`, `CANVAS_SESSION_KEY`, `CANVAS_PROJECT_ROOT`,
`OH_BACKEND` (the default for new topics).

### DNS for canvas.local

`canvas.local` did not work because no record existed: pihole had only `code.home.local` and
`openhands.home.local`, and the short form resolves through some domain-expansion I did not dig into. Both
forms were added explicitly — `canvas.home.local` and `canvas.local` → 192.168.1.232 — in `pihole.toml`
(the `hosts` array) and in `hosts/custom.list`. Verified from the PC: both resolve, and the UI and `/api`
return 200.

### There is no authorisation — deliberately

The decision: a local server, no passwords needed. So basic auth is not added to `canvas.local` or
`openhands.local`, and legacy on `3000` stays reachable on the LAN directly. The Canvas port is still kept
closed (`127.0.0.1`), not for protection but because its ingress adds the session key itself — an open
port would mean an unauthenticated API by construction.

### The conversation monitor is two-headed too

`oh-conversation-monitor` polls both backends. The checks do not map across one to one:

| check | where it applies | why |
|---|---|---|
| the sandbox died | legacy only | this is its silent message-eater: `send-message` returns 409 and the text you typed is lost. Canvas has no sandboxes |
| `error` / `stuck` | both | Canvas has `stuck` as its own status, so it counts as an error |
| a hang (25 min without updates) | both | a conversation reporting `running` and not moving is suspicious regardless of backend |

The transport differs too: legacy through the host's published port, Canvas through `127.0.0.1:8000` —
exactly where this script lives. The `docker exec … curl` workaround is no longer needed. An unreachable
Canvas is not an error: the stack may simply not be installed, so a connection refusal is skipped
silently.

Messages gained a backend label: `ERROR [canvas] conversation …`, and the deduplication keys now contain
the backend's name.

### Sandbox noise: the signal was narrowed

Changing the key format reset the deduplication and the monitor re-reported history — **20 messages in
ntfy and Telegram in a single run**. The state was backfilled so that a format change cannot replay the
past again.

But the signal itself was noisy: `PAUSED` is a **normal** resting state. The sandbox reaper deliberately
pauses idle ones under memory pressure and brings them back when RAM allows; reporting that for
conversations nobody is working in turns a real warning ("your message was lost") into background.

A sandbox warning is now raised only where it is worth something:

- the conversation is bound to a Telegram topic — that is where the work is, and where a lost message
  hurts, or
- it moved in the last 30 minutes, i.e. it is probably still in use.

Everything else is skipped silently. Verified: the first run after the change — 0 messages, with both
backends genuinely polled (legacy 25 conversations, Canvas 1).

### LLM profiles in Canvas (and why the UI said the model was not configured)

Canvas keeps a **separate store of LLM profiles** (`/root/.openhands-canvas/profiles/*.json`), and the UI
looks there rather than at `agent_settings.llm`. My `PATCH /api/settings` wrote the model and the key into
the agent's settings — after which the API honestly reported `llm_api_key_is_set: true` — but the profile
created by the wizard had `api_key_set: false`. Hence the "Your LLM isn't set up yet" message.

A profile is written with `POST /api/profiles/{name}` carrying `SaveProfileRequest {llm,
include_secrets}`. Without `include_secrets: true` the key is accepted and **not saved** — the same lesson
that once cost three profiles on legacy.

Eight profiles were created, named after the LiteLLM aliases (because that is what `/model` shows and what
the bridge's `/tier` switches):

| profile | what for | cost |
|---|---|---|
| `reasoning` | daily work, many steps — **active** | free |
| `plan` | the strongest free one, planning | free |
| `review` | code review; the critic uses it too | free |
| `bulk` | bulk mechanical work | free |
| `code` | edits in code | free |
| `fast` | quick small answers | free |
| `plan-paid` | a paid reserve for planning | ceiling $0.30/day |
| `review-paid` | a paid reserve for review | ceiling $0.15/day |

Each was created from an existing profile as a template rather than from a minimal LLM object — otherwise
the tuned fields would have been lost (`reasoning_effort: high`, `timeout: 300`, `num_retries: 5`, 24h
prompt cache).

All the fields: `model: litellm_proxy/<alias>`, `base_url: http://192.168.1.162:4000`, and the key is a
LiteLLM virtual key. Switching in the chat is `/model`, and it preserves the history, the working
directory and the task's state.

### One path to the projects in both backends

At first I mounted the projects in Canvas the way its documentation says — `/projects/...` — while in
legacy they live under `/workspace/...`. That would have created a silent discrepancy: the shared-code
map, the `project-selection` skill and every `AGENTS.md` refer to `/workspace/<project>`, so the agent in
Canvas would look for directories that are not there. The mount point is arbitrary and the references are
many — so Canvas mounts into `/workspace` too.

Verified in a live conversation: `working_dir: /workspace/kontrl`, `pwd` returns the same path, and the
project's `AGENTS.md` is read.

`libs/` is deliberately absent from the directory list — moving the libraries waits for their private
repositories, so that the path and the remote URL change once. The map already marks `@foundation` and
`php-foundation` as internal libraries, so the flat layout misleads the eye, not the substance.

### The move into `libs/` — done on 2026-08-05

The decision changed: we are not waiting for the private repositories, the structure has to be the same
everywhere. Moved in the source (the WSL tree, which is also `D:\Domains` through a symlink), from where
the change travelled to the cloud and to the server.

```
Domains/libs/@foundation        Domains/kontrl      the applications stayed at the top
Domains/libs/php-foundation     Domains/vicus
                                Domains/components  published packages — separate
```

The order that saved the data: **pause all three syncs first**, then `mv` in the source, and only then let
the cloud learn about it. The server had its own syncs on `/Domains/@foundation` and
`/Domains/php-foundation` — had the cloud changed first, they would have lost their remote, and a sync
without a remote deletes the local copy.

What had to be fixed (the list for the next such move):

| what | detail |
|---|---|
| vite aliases | 6 in `kontrl/vite.config.ts`, 6 in `vicus/vite.config.js` |
| composer | the path repository in both `composer.json` files |
| **the composer symlink** | `vendor/kontrl/foundation` was **dangling** after the `mv` — PHP would have failed at autoloading, not at a config check |
| **ddev** | `docker-compose.siblings.yaml` on **both sides** of the mount: the symlink is relative and from inside the container resolves to `/var/www/libs/…`, so the container path had to move too |
| project skills | `frontend-build` in kontrl and vicus |
| the `project-selection` skill | the list of paths |
| mounts | `openhands-serve.service` and the Canvas stack: two directories → one `/workspace/libs` |
| MEGA syncs | two syncs removed on the server, one created on `libs/` |

Build artefacts (`dist/`, `public/build/manifest.json`, `composer.lock`,
`vendor/composer/installed.json`) mention the old paths and will be rewritten by the next build and
`composer update` — deliberately left alone.

Verified in a live conversation: from `/workspace/kontrl` the agent reads
`../libs/php-foundation/composer.json` (the `kontrl/foundation` package) and sees
`../libs/@foundation/theme-core`.

#### Two bugs in the map generator that this very move exposed

Both were **silent** — the map did not fail, it simply lost dependencies:

1. `resolve()` tried only one segment after a container. `../@foundation/app-widgets` matched
   (`@foundation/app-widgets` is a node), while `../libs/@foundation/app-widgets` was checked as
   `libs/@foundation`, which has no manifest and is therefore not a node — and the edge vanished. Now the
   longest prefix that is a node is taken; nesting depth no longer matters.
2. The regex did not allow `@` in the **second** path segment. Before the move `@foundation` was the first
   segment, where `@` is permitted, so the problem never showed. Because of it, four shared frontend
   packages looked as though nobody consumed them.

The symptom that exposed this: the map suddenly said "applications 2, without consumers 10" instead of "3
and 6". After the fixes kontrl and vicus pull all of `libs/@foundation/*` again, and the list without
consumers holds the same six components as before.

One more small thing from the same batch: step 9 of `oh-apply-config` synced the skills into Canvas with
`rsync`, which is not on this host — so the step would have failed every time. Replaced with `cp`.

### Tokens in Canvas: what a request consists of

The measurement has to come from the conversation's own `SystemPromptEvent`, and there are two traps I got
wrong twice: a request with the filter `kind__eq=SystemPromptEvent` returns a **truncated** event without
`dynamic_context`, and the statistics key here is `default`, not `agent` (as in legacy).

A trivial move (`/workspace/kontrl`, a one-word answer) — **25,568 input tokens**:

| part | tokens | governed by |
|---|---|---|
| the system prompt | ~4,200 | nothing |
| tool schemas | ~11,000 | the tool sets + MCP servers |
| `REPO_CONTEXT` | ~5,200 | the **project's** `AGENTS.md` + `CLAUDE.md` |
| the skill catalogue | ~3,000 | `disabled_skills` |

`REPO_CONTEXT` is the main difference from legacy: there the working directory was `/workspace` (with no
`AGENTS.md` of its own), so nothing was injected and the agent read the rules with commands. Here the
working directory **is** the project, so its rules arrive in every request. For kontrl that is `AGENTS.md`
1,997 + `CLAUDE.md` 15,210 characters. This is not waste: on legacy the same agent spent separate calls on
reading them (measured 20k → 29k for one move).

The comparison: legacy 18,978 tokens for a trivial move, Canvas 25,568. The difference is exactly those
project rules plus a slightly larger system prompt. Prompt caching works in neither
(`cache_read_tokens: 0`) — free NIM does not have it.

### What was removed

**A broken MCP was killing conversation creation.** Two stdio servers had been added through the GUI:
`@browsermcp/mcp` opens a WebSocket and waits for a browser extension — impossible inside a container, so
it crashes at start-up. MCP tools are created while a conversation is being built, so `POST
/api/conversations` returned **500 and no conversation was created at all**. One broken server takes the
whole backend down with it. `browser_mcp` and `playwright` were removed (the second duplicates the
built-in `browser_tool_set` — the same thing we removed on legacy for 4.9k).

**22 unnecessary skills** — a saving of **1,574 tokens on every request** (27,142 → 25,568):

- 18 from the marketplace: they get in despite `load_public_skills: false`, because they come through a
  separate channel (`marketplace_path`) — the flag's name is misleading. These are `github*`, `docker`,
  `npm`, `prd`, `release-notes`, `research-brief`, `security`, `qa-changes`, `iterate`, `code-review`,
  `code-simplifier`, `agent-memory` and others;
- 4 from the `caveman` family — an answer style for chat, of no use to an agent editing files.

Kept deliberately: `ponytail` (the laziness ladder, referenced by `00-defaults`), `safe-code-changes`,
`project-selection`, `cross-project-work`, `serverkit-testing`, `model-tiering`, `language-consistency`,
`self-infrastructure`, `compress`.

### What else could be removed (not done without a decision)

| what | saving | price |
|---|---|---|
| `browser_tool_set` | ~2,300 | the agent will not be able to look at pages; playwright is already gone |
| `context7` | ~2,100 | library docs; partly covered by `websearch` |
| shortening `kontrl/CLAUDE.md` | down to ~3,800 | 15,210 characters — the largest single piece of context |

### Switching projects — works

The working directory is set per conversation, and the rules that arrive are that project's. Verified with
two conversations:

```
/workspace/kontrl   25,581 tokens, context 32,438 characters, the agent named kontrl
/workspace/vicus    23,960 tokens, context 26,431 characters, the agent named vicus
```

The difference in volume is the size of each one's `CLAUDE.md`. Both mention the neighbouring project,
because their own rules describe the shared code — that is not context leaking.

### `kontrl/CLAUDE.md` shortened — 25,581 → 21,589 tokens per request

A project's `CLAUDE.md` is injected into **every** request when the working directory is the project
itself. In kontrl it was 15,210 characters, i.e. ~5,167 tokens every time. It was not cut but redistributed
to places that load on demand:

| where | what moved | size |
|---|---|---|
| the `kontrl-decisions` skill | why dispatch is by day, the three sources of invoice lines, schema-driven CRUD, design tokens, confirmations | 7.8 KB |
| the `kontrl-practices` skill | the traps (tenant scoping, strict Eloquent, migrations, i18n/permissions/icons, WSL+DDEV) and the test/build commands | 8.7 KB |
| `docs/OPEN_WORK.md` | plans and things deliberately deferred (the tariff ceiling, PSP, CI, landing polish) | 3.3 KB |
| left in `CLAUDE.md` | the product, the repo layout, the stack, the domain model, an index of "where the rest is" | 6.1 KB |

Skills work through progressive disclosure: only the name + description (~300 characters) travels in each
request, and the body arrives when the agent invokes it. So nothing is lost, and the constant part fell by
**3,992 tokens**.

Measured on the same project: `REPO_CONTEXT` 20,669 → 5,525 characters, the full request 25,581 → 21,589.
In vicus `CLAUDE.md` is still full (23,960 tokens per request) — the same operation has not been done
there yet.

The files were changed in the working tree only; nothing went into git.

### When MCP spends tokens

**Every time.** Each tool's schema — its name, description and the JSON schema of its arguments — enters
every request, because a model cannot call what it cannot see. That is a property of function calling, not
a setting: this version has no dynamic loading of tools.

Measured per server: `context7` — 2 tools, but ~2,100 tokens (the description of `resolve-library-id`
alone is 1,393); `serverkit` — 13 tools, ~1,000; `websearch` — 3, ~400. So the number of tools is not
proportional to the cost: one verbose description costs more than thirteen terse ones.

The consequence: a server needed once a week is paid for in every request. The ways out are to keep the
set small, or (a possibility worth checking) to hand different sets to different topics: in Canvas
`agent_settings` are passed **per conversation**, so the bridge can give a frontend topic the browser
tools and a backend topic none.

### Why the context in Canvas was larger than in legacy

Not through inefficiency, but through the difference in the working model:

| part | legacy | canvas |
|---|---|---|
| the system prompt | 3,934 | 4,195 |
| tool schemas | 14,206 | 10,989 |
| `REPO_CONTEXT` | **0** | 1,381 (after shortening; it was 5,167) |
| the skill catalogue | ~0 | 2,942 |
| **total** | **18,978** | **21,589** |

In legacy the working directory is `/workspace`, which has no `AGENTS.md` of its own, so the project's
rules were not injected at all: the agent read them with commands (measured 20k → 29k in a single move for
that alone). In Canvas the directory *is* the project, so the rules arrive ready. Canvas shows the skill
catalogue in the request itself — legacy did not send it.

So Canvas pays ~2.6k tokens up front for what legacy spent separate calls on.

## Telegram: the action trail, `/plan`, `/todo` and the language of answers

Everything below is in `/opt/stacks/studio-bridge/bridge.py` (bind-mounted into the container, so after an
edit a `docker compose restart` is enough — no rebuild).

**An action trail instead of a counter.** `tool_summary(ev)` turns a tool call into one line: "Read
StripeGateway.php", "Created PLAN.md", "Ran: php artisan test --filter Tariff", "Switched to code". The
live bubble is held by `tools_apply()` — one message per run, debounced at 20 s, the last
`TOOL_TRAIL=12` lines, consecutive repeats not duplicated, the rest folded into "N earlier". After the
agent answers, `tools_clear()` does not delete the bubble but leaves it as the trail of the work.

The same trail is now in the transcript: `_trail_block()` is used by `history_lines()`, so `/sync` and
`/reload` show a list of actions rather than "⚙️ tools: 50". It is the same function in both places —
one format.

**`/plan` looks where the file actually is.** The first version tried names (`PLAN.md`, `docs/PLAN.md`)
through `GET /api/conversations/{id}/workspace/{path}` — a static server rooted in the conversation's
working directory, which is an empty `/home/openhands/workspace/project/<id>`. Now:

- `written_docs(cid)` reads the conversation's event stream and takes every `.md`/`.txt` the agent
  **wrote** (`file_editor` with `create`/`str_replace`, not `view`) — the plan is called whatever the
  agent called it;
- `plan_roots(cid, key)` — the conversation's working directory, the directories of bound projects, then
  `/workspace`;
- reading goes through `read_file()`: `GET /api/file/download?path=<absolute>` on Canvas and
  `GET /api/v1/app-conversations/{id}/file?path=` on the legacy backend;
- `/plan <path>` takes the given path (absolute or relative to the roots), `/plan <number>` takes a file
  from the written list, and with no arguments the first one found is shown plus a line "also wrote: …".

**`/todo`** first reads the `task_tracker` state from the events; if there was no tracker it extracts
`- [ ]`/`- [x]` items from the plan file (`checkbox_lines`); if there are none either, it names the plan
it found and its size instead of saying "nothing". The cause of that emptiness was removed in the rules:
`01-workspace.md` now requires the plan to be written as items and mirrored into `task_tracker`.

**Tables.** A table cell is plain text — Telegram renders neither `**0**` nor backticks inside one, so
the markup leaked into the chat literally. `strip_inline_md()` removes it on both paths (the native rich
table and the monospace fallback), leaving the words.

**The language of answers travels on two channels.** The full section in `00-defaults.md` (an always-on
skill) now stands **first** in the file, because a model weighs the start of the context more heavily;
and a short version is in `/etc/openhands/system-suffix.md`, which `oh-suffix-patch.py` distributes to
both backends. The duplication is deliberate: the suffix is known to reach conversations created by the
bridge, while GUI conversations never see it — there the skill does the work. The rule separates two
cases: **text for the user follows the request's language** (including the `finish` summary, because that
is the answer), and **artefacts keep their own conventions** (code, identifiers, commits, `PLAN.md`).

## Telegram: topics, `/sync` without duplicates, and how long the action card lives

**Probing a topic must not change it.** Telegram has no read-only API for a topic, and
`message_thread_id` is only validated when the call actually changes something: `editForumTopic` with no
fields and `sendChatAction` both answer `ok=true` even for a deleted topic (verified). So `topic_alive()`
renames the topic to **the same** name: `TOPIC_NOT_MODIFIED` means alive, `TOPIC_ID_INVALID` means gone,
and nothing moves in the chat. For that to work the name is stored in the binding (`topic_name`) on
creation and on every rename; `BINDING_PREFS` carries it across, because the name belongs to the topic,
not to the conversation. For old bindings without a name there is a fallback probe: a quiet "⌛" message
that is deleted immediately.

**`/sync` no longer creates a second topic for the same conversation.** `topic_for_conversation()` looks
for a topic in the chat that already belongs to this conversation — by `conversation_id` or by
`prev_conversation_id`. The second field is written by the poller's self-healing: when a conversation is
missing on the current backend (404) it clears `conversation_id` but keeps the topic — which is exactly
why the next `/sync` considered the conversation new. The topic is now reused (reported as "the same
one"), and `/sync force` does not clone every topic in the chat. At the end `/sync` reports how many
topics were left without a conversation — those are deleted by hand with `/close` or `/delete`.

**How long the action card lives.** One card per agent turn: every tool call is written into it, edited
no more often than once per `TOOL_EDIT_SECONDS=20`, showing the last `TOOL_TRAIL=12` lines. A new card
starts only when the agent **has said something** — then the previous one freezes as the trail of what
led to that answer. The card's state (message id, counter, trail) lives in `data/state.json` under
`tool_bubbles`, so restarting the bridge no longer spawns a new card — previously every
`docker compose restart` orphaned the current one. If the card's message is deleted by hand in the chat,
`DEAD_MESSAGE` catches it and the next action creates a new one.

## The model tier is chosen by the bridge, not by the agent

The agent has a `switch_llm` tool, its description lists all 52 profiles, and the always-on rules tell
it to work across three tiers. In practice it does not switch: in a 190-event conversation that wrote
an entire billing layer, `switch_llm` was called **not once**. So the bridge decides:

- `wanted_tier(text)` reads the words of the request: plan / think / how best / architect / estimate /
  compare → `plan`; check / review / find bugs → `review`; do / implement / add / fix / write / test /
  refactor → `code`. That order on purpose: a mixed "plan it and do it" is planning, and it is cheaper
  to be wrong towards review than towards code.
- `auto_tier(key, cid, text)` switches a conversation when the needed tier differs from the current one,
  and **leaves alone** a topic with a pinned tier (`/tier <profile>`) — a manual choice outranks it. The
  switch is announced in the chat as one line: an invisible model change is worse than none.
- Words without a request ("ok, thanks") change nothing.

Fixed alongside: `/new` computed a topic's pinned tier and **did not apply it** — a topic with
`/tier code` still started on the default profile from the settings.

## One progress card: actions and thoughts together

Two bubbles that edit themselves cannot hold a chronology: actions that came after a thought were being
appended to the card **above** it. Splitting the card per thought means four messages a minute. So there
is one card: the list of actions, with the current thought underneath (`progress_apply`,
`progress_body`). When the agent answers, the thought disappears and the trail of actions stays as the
record of what led to the answer.

## What "stuck" means

The `stuck` status is set by the SDK's detector when it sees an action → observation → same action loop
(`stuck_detector.py`: "Alternating Action, Observation loop detected"). The conversation really is
standing still afterwards: no events, no model calls — but it is not dead and continues on the next
message. So the stuck notice now names **what** is looping (`repeated_action()`) and says what to do:
write the next step, or press "🔁 Retry".

## Searching in the sandbox: `rg`, never `grep -r`

Measured on this workspace: `grep -r FoundationServiceProvider kontrl/ vicus/` — **45 seconds** (kontrl
alone is 1.2 GB with `vendor`, `node_modules`, `dist`, on a network-mounted directory). The same through
`rg` — **0.013 s**, because ripgrep honours the project's ignore rules.

The Canvas image is built upstream, so a static binary is mounted the same way `gen-image` is:

    /root/canvas-workspace/rg  ->  /usr/local/bin/rg:ro     (in the agent-canvas compose)

The rule in the always-on `01-workspace.md` requires `rg` and forbids searching from the repository
root; where only `grep` exists, aim it at `app config database routes resources` and exclude
`--exclude-dir={vendor,node_modules,dist,.git}`.

The same file carries the anti-loop rule: **the same command twice is a signal, not a step.** Varying
the same pattern across other directories is still the same step. And separately: if a search found
something that does not fit the task, suspect a namesake before suspecting your pattern.

## Always-on context: 13.2 → 8.3 KB, and why the suffix almost disappeared

Measured, not assumed: a conversation was created with an **empty** `system_message_suffix` and still
answered with the canary planted in `00-defaults.md`. So the always-on skills arrive by themselves, and
the suffix was duplicating them in every request.

| file | was | became |
|---|---|---|
| `00-defaults.md` | 4,730 B | 3,372 B |
| `01-workspace.md` | 5,711 B | 4,342 B |
| `system-suffix.md` | 2,659 B | 632 B |
| total | 13,100 B | 8,346 B |

Every rule is still there — only the prose around them went, leaving the concrete numbers that make a
rule work (45 s against 0.01 s on a search; the `FoundationServiceProvider` namesake). One rule stayed
in the suffix — the language one: it failed twice in one evening, it is four lines, and the legacy
backend is the only one where skill loading has not been canary-tested.

## Getting out of a loop: two automatic rungs, then the user

The `stuck` status in Canvas sticks: the SDK detector saw an action → observation → same action loop
once, and the status remains even after the agent has moved on. So the bridge no longer reports on
status — it reports on **silence**: `STUCK_QUIET=60` s with no new events. The message now names the
idle time rather than the working time (the old "after 6 min of work" read as "hanging for 6 minutes").

Then a ladder, `STUCK_WINDOW=900` s:

1. **First loop** — the bridge tells the agent what exactly is repeating and demands a different route;
   same model.
2. **Second** — it moves a tier up automatically (`stronger_tier`: code → plan → reasoning → review) and
   asks it to continue. Why the model and not the tool: `grep` was returning a perfectly normal 252 B
   every time while the agent repeated the same command and ignored the result.
3. **Third** — `agent_control(stop)` and a question to the user. No more automation.

A pinned `/tier` is not overridden — the second rung then simply retries and says so.

The count resets when the agent **actually moved on**: `note_progress()` clears the ladder if the poll
saw an agent reply (or a `finish`), or eight different steps in a row. Otherwise ten minutes of good
work would land on the third rung because of an unrelated loop.

## The progress card carries thoughts too

Thoughts are no longer a separate line under the list but part of the same trail, in order: the thought
stands before the actions it explains. They come from `ActionEvent.thought` — what the GUI shows
("Phase 0.1 files are in place. Let me verify…") and what the bridge did not read at all, looking only
at `MessageEvent.llm_message.reasoning_content`.

## The anti-loop hint is built from evidence, not from a template

`loop_evidence(cid)` looks at the last 24 events, finds an action repeated ≥3 times and **takes its
observation** — because an empty result and an identical non-empty result are different failures that
need different words. Then `loop_advice()` writes the hint for the class:

| class | what the agent saw | what it is told |
|---|---|---|
| `empty` | 0 B | "empty is already an answer — it is not in this place" |
| `same_output` | the same N times | the result is quoted back inside a fenced block |
| `no_command` | `command not found` | this environment: PHP through ServerKit, `run_tests` / `run_php` |
| `bad_args` | `Extra inputs are not permitted` | the **arguments** were rejected: only fields from the schema |
| `no_replacement` | `No replacement was performed` | `old_str` did not match — read the region verbatim |
| `bad_path` | `Invalid path parameter` | an absolute path from `/workspace/…` |
| `denied` | `Permission denied` | `.debris` and the like — exclude from the search |
| `missing` | `No such file` | do not guess the name; look at the directory or the config |

The classes are not invented — they are what an agent actually span on in one run: 6× `php artisan test`
(no php), 4× `grep` with empty output, 3× `grep` with the same 83 B, 1× `serverkit_run_tests` with a
`timeout` argument it made up.

## Finishing with open items is not finishing

`push_unfinished()`, on a `finished` status, compares the tracker against the claim: if any `◻️` or `⏳`
remain, the agent gets the list of them and an instruction to continue, and the user gets a line —
"finished with N open, attempt K of 3". Three attempts, then it is the user's decision: a model that
does not close its own list will not be argued into it.

Verified on a live run that ended with two open items (`Fix vicus TariffExpiryCheck bugs`, `Run PHP
tests`): after the nudge the agent updated the tracker and was in `serverkit_run_tests` twelve seconds
later.

### Shapes of a loop, not just "the same command"

`loop_evidence()` recognises four shapes, in this order:

| shape | sign | what the hint adds |
|---|---|---|
| `identical` | ≥3 identical action signatures in a row | "you repeated the same thing N times" |
| `alternating` | the last 4 actions are A B A B | "two actions that undo each other are standing still" |
| `variations` | same target, a different pattern each time | "changing the pattern is not a new step" |
| `errors` | ≥3 of the last 5 observations look like failures | "the cause is shared — the environment or the path, not the syntax" |

The `tool_error` class catches any observation that looks like a failure (`error|failed|timeout|refused|
exception|unable to`…) but matched no specific class: instead of the wrong "same result, you already
have it", the agent hears "the tool is returning an error, repeating will not help — read the text and
take another route".

If nothing classifies, the fallback: "the step is not moving… try another approach — another tool,
another route, or a smaller step", with the last output received, if there is one.

## Reply buttons: when the question is real

`extract_options()` decides whether to attach buttons to an agent's message. The rules, in order:

1. **An anchor** — the last `?` or an options marker ("Options:", "Choose:"). **Both** are checked: a
   message can end with a question while the options sit above it.
2. The anchor must be within 400 characters of the end — a report mentions a question mark in passing;
   an agent that is asking, asks last.
3. Options are taken **only after** the anchor: a list above it is work done, not answers. Both a list
   in lines and one inlined into a single line (`1) … 2) … 3) …`) are recognised.
4. Each option is trimmed at a sentence boundary; anything resembling a changelog (`→`, `.php`, ending
   in a colon) or longer than 70 characters is dropped.
5. With no list, "A or B?" is split into two buttons carrying the alternatives themselves.
6. Failing that, Yes/No — but only when the last **sentence** (not line) is short and has no question
   word (what, which, how, where, when, why, who, how many).
7. The text of the question asked is stored in the binding state, so restarting the bridge does not ask
   twice.

### How this was verified

Not with hand-invented examples but with a model: in a separate conversation it wrote batches of 12
messages it **could plausibly send** while working on kontrl/vicus, and labelled them itself
(`options` / `yesno` / `none`). Three runs in a row:

| run | exact | what it found |
|---|---|---|
| 1 | 11 of 12 | options with no question mark ("Ways to reduce:") |
| 2 | 4 of 12 | yes/no measured a line's length, not a sentence's; inlined options; "A or B" |
| 3 | 8 of 12 | both anchors at once; a different conjunction |
| 4 | 12 of 12 | — |

The second run is the instructive one: the first scored 11 of 12 not because the filter was good but
because the cases happened to be easy. One run proves nothing.

### The question format is in the rules as well

Parsing always lags behind a model's inventiveness, so the other half is stating how to ask. `00-defaults`
gained a section, "Asking the user: the question goes last":

- the question comes **last**, on its own line, ending in a question mark;
- alternatives underneath, one per line, phrased as the answer itself ("Move it into a separate npm
  package"), up to ~70 characters;
- one question per message; do not bury it inside a report;
- a report that merely lists open questions must not end with a question mark.

The run after that rule was added found the last **false positive**: in a report ending "…Coverage 92%.
Open questions: is a chunked export needed for >50k rows?" the "A or B" split turned the heading "Open
questions:" into a button. The left half is now discarded if it ends in a colon or contains words like
"questions", "options", "notes".

Together the always-on context came to 9,201 B — the question rule added ~700 B to the compressed 8,346.

### Word checks are bilingual

The interface is in one language, but the agent regularly writes in English (reports, `PLAN.md`,
sometimes the chat) and so does the user. A word-based check that knows only one language **silently does
nothing** in such messages — no buttons on a question, no tier switch on a request. So every list has
both halves:

| check | first language | English |
|---|---|---|
| choice separator | "чи", "або" | `or` |
| options marker | "опції:", "варіанти:", "обери:" | `options:`, `variants:`, `choices:`, `pick:`, `either:` |
| heading ≠ option | "питання", "варіанти", "нюанси", "деталі" | `questions`, `options`, `notes`, `details`, `todo`, `open`, `pending` |
| question words | "що", "як", "де", "коли", "чому", "хто", "скільки" | `what`, `which`, `how`, `where`, `when`, `why`, `who` |
| model tier (`TIER_HINTS`) | ~30 words | `plan`, `design`, `compare`, `audit`, `review`, `check`, `verify`, `implement`, `refactor`, `write`, `create`, `migrate`, `patch`… |

Verified in both languages, 9 of 9: `Should I move it to a separate npm package or keep the path alias?`
produces two buttons with the alternatives; `Plan the billing refactor` → `plan`; `Write tests for the
gateway` → `code`.

### Tier words: 211 entries, three languages, five tiers

`TIER_HINTS` had ~50 entries, none in one of the three languages, and never used `fast`/`bulk` at all —
so a request phrased differently from my guess switched nothing, silently. Now:

| tier | stems | whole words | total |
|---|---|---|---|
| `plan` | 40 | 27 | 67 |
| `review` | 24 | 15 | 39 |
| `code` | 50 | 25 | 75 |
| `bulk` | 3 + pairs | 2 + pairs | 15 |
| `fast` | 9 | 6 | 15 |
| | | | **211** |

Two structural changes, more important than the count:

**Inflected languages get stems, English gets whole words.** A stem covers every form of a verb, because
inflection makes whole-word matching pointless. Substring matching in English, on the other hand, was a
bomb: `test` matched inside *latest*, `check` inside *checkout*, `add` inside *address*. Every English
word is now bounded.

**`bulk` requires two independent signals** in any order — scale ("everywhere", "across all files") **and**
a change verb ("replace", "rename", "migrate"). A phrase stem broke on word order, which is free in some
of these languages. The pair is safer too: "it works fine everywhere" has the scale signal without a verb
and will not fall into a cheap tier.

Verified with 33 cases across three languages, plus the substring traps — 33 of 33.

## Batching actions: a step costs a whole context

Measured on a run about tariffs: **518 model calls, 35.16M input tokens** — about 68k tokens per step,
because every step resends the entire conversation. The cost is not the command or its output, it is the
exchange. So three check commands joined into one save ~136k tokens regardless of what they do.

The rule in `01-workspace.md` ("One call, several checks") asks for anything known in advance to go into
one call with labelled sections:

    rg -n "TariffOrder" kontrl/app | head -20
    echo "=== billing config"; sed -n '1,40p' kontrl/config/billing.php
    echo "=== composer"; grep -n guzzle kontrl/composer.json

Trim every section (`head`, `sed -n`, `--max-count`), or one call floods the context it just saved.

**What not to batch** — and this is half the rule:

- **writes that need reviewing** — `file_editor` per file gives a diff you can see and revert;
- **anything with git** — the hook reads the command it was given; a script hiding a `git add` inside
  turns a prohibition into a coincidence;
- **steps that depend on the previous result** — if the second command is unknowable until the first is
  seen, that is a decision, not a batch;
- **long or risky things** — migrations, installs, test suites: separately, so a failure is unambiguous.

### Multi-select: several answers to one question

Buttons used to be single: a tap sent the option and closed the question. But "which drivers should we
add?" has more than one right answer, and the only way was to type the list by hand — exactly what
buttons exist to avoid.

The marker is **explicit, not guessed**: the agent ends the question with "(select all that apply)" or
"(multiple)". A heuristic deciding for itself whether a question is multi-select would be wrong in both
directions, so the decision belongs to the agent — and that is written into `00-defaults`.

What the bridge does when it sees the marker:

    ◻️ NovaPay   | ◻️ Fondy          a tap toggles ◻️ / ✅ in place
    ◻️ LiqPay    | ◻️ WayForPay      (editMessageReplyMarkup, no new messages)
    ▶️ done (2)  | ✍️ as text         "done" sends the selection as one line

The agent receives `1) NovaPay; 3) LiqPay` — numbered from the original list, so the answer reads without
the keyboard's context. The selection lives in the binding state (`ask_open`), so restarting the bridge
mid-question does not lose what was already tapped — verified by restoring after a simulated restart.

## Asking through a tool, not by parsing prose

**The SDK has no native "ask the user".** Checked: 21 event classes, of which only
`UserRejectObservation` touches interaction; in the API only `respond_to_confirmation` (accept or reject
a risky call) and `confirmation_policy`. `ask_agent` is the opposite direction — asking the agent from
outside.

**But there are `client_tools`** — a supported SDK mechanism: the client registers a tool as JSON in
`POST /conversations`, the agent calls it, and the arguments arrive in the event stream. The bridge now
registers `ask_user_v1` in every conversation it creates:

    action: {"question": "Which payment providers should we connect first?",
             "options": ["NovaPay", "Fondy", "WayForPay", "LiqPay"],
             "multiple": true, "kind": "ClientAction_ask_user_v1"}

The arguments appear **both** in `action` **and** in `tool_call.arguments`, so our REST poller sees them
— no rewrite to websockets required. `multiple` is set by the agent. After the question the turn ends
(`finished`) and the answer arrives as an ordinary message: the same flow as before, minus the guessing.

Prose parsing **stays as the fallback**: conversations created in the GUI do not have this tool, and an
agent is free to simply write a question as text.

### The trap I walked into twice

A client tool's name is bound to its schema **for the whole server process**: `ClientAction_<name>` is
registered globally. I registered `ask_user` with the wrong field (`input_schema` instead of
`parameters`) — and every later attempt with the correct schema got a 422 until Canvas was restarted.
Then the same with `ask_user_v1`, because **field descriptions are part of `parameters`**: reword a
description and it is a different schema.

The rule: the spec in `bridge.py` is the single source; changing the schema means a new name (`_v2`), not
an edit.

## Automations: the service is already running, webhooks are not

The automation service **does not need bringing up** — it is part of Canvas and already alive. I first
looked at the wrong path (`/api/automations`, `/v1`); the right one is `/api/automation`:

    GET /api/automation/health           -> {"status":"ok"}
    GET /api/automation/v1               -> {"automations": [], "total": 0}
    GET /api/automation/v1/capabilities  -> ready: true

The database is at `/home/openhands/.openhands/automation/automations.db`. Authentication is the same
session key as the rest of the Canvas API (`X-Session-API-Key` or `Bearer`).

**What is available and what is not** (from `capabilities`):

| capability | state | why |
|---|---|---|
| `cron` | works, minimum 60 s, 599 time zones | — |
| `event` / webhooks | **unavailable** | no `AUTOMATION_WEBHOOK_SECRET`; and the agent server has no public address, so external deliveries would not arrive anyway |
| `presetPrompt`, `presetPlugin` | works | a natural-language prompt or a plugin |
| `conversationDispatch`, `mcpTools`, `repoClone` | works | — |
| `kvStore` | disabled | `config.kv.enabled` is false |
| run timeout | 1800 s | — |

The condition in `capabilities_router.py` that decides all of it:

    builtin_sources = sorted(BUILTIN_SOURCES) if config.service.webhook_secret else []
    trigger_kinds = ["cron", "event"] if event_sources else ["cron"]

Instead of webhooks the skill itself suggests "Polling as a Webhook Alternative" — a cron automation that
polls an external API.

### What we enabled on our side

- The `openhands-automation` skill was taken out of `disabled_skills` (it was among 65 cut) — in
  `settings.json`, `agent-profiles/{default,backend,frontend,lite}.json` and in the legacy backend. The
  Slack skills stayed disabled.
- A trigger skill of our own, `automations-here` (1.8 KB, loaded only on words like "automation", "cron",
  "schedule", "daily"): it says the service is local, gives `OPENHANDS_HOST=http://agent-canvas:8000` and
  the secret's name, and explicitly forbids proposing a webhook trigger. Without it the skill would go to
  `https://app.all-hands.dev`, which is its default host.
- The key is stored where it belongs: `PUT /api/settings/secrets` (not POST — that returns 405) under
  `AUTOMATION_API_KEY`, and the bridge passes it into each of its conversations with a separate
  `POST /conversations/{id}/secrets`.

### The `secrets_encrypted` trap

I first passed the secret in the body of the conversation-creation call and set
`secrets_encrypted: False` so the value would be taken as plain text. That killed the conversation before
its first step:

    LLMAuthenticationError: LiteLLM Virtual Key expected. Received=gAAAAABqdJFRlgzIdvPTQ…,
    expected to start with 'sk-'

The flag describes **all** secret material in the request, including `agent_settings.llm.api_key`, which
the bridge copies from settings **already encrypted**. So a plaintext secret cannot go into the same
envelope — only as a separate request after creation.

## MCP servers removed, and what covers each of them now

| removed | what it gave | covered now by | cost of bringing it back |
|---|---|---|---|
| `playwright` | 24 browser tools | the built-in `browser_tool_set` (navigate, click, type, snapshot, screenshot, console, network) | ~4.9k tokens on every request |
| `@browsermcp/mcp` | control of the user's own browser | the same `browser_tool_set` | **do not bring back**: it waits for a browser extension over WebSocket, dies on startup in a container and took `POST /api/conversations` down with it — no conversation could be created |
| `server-sequential-thinking` | a step-by-step "chain of thought" | the built-in `think` plus `reasoning_content` on `plan`/`reasoning` models | duplicates what the model already does |
| `mcp-server-time` | the current time | `agent_context.current_datetime` (below) | not needed |
| `mcp-server-fetch` | fetch a URL | `websearch` (searxng), `browser_tool_set`, and plain `curl` in the terminal | not needed |
| `memory` + `redis` | external memory between conversations | `load_memory: true`, projects' `CLAUDE.md`/`AGENTS.md`, `shared-map.md`, `PLAN.md`, `task_tracker` | redis existed only as storage for memory |

The reason is not "superfluous" but **the price of schemas**: MCP tools are described in every request.
Measured on `SystemPromptEvent`: 108 tools = 39,130 tokens, 45 tools = 14,206. So removing `proxmox` (44)
and `playwright` (24) is ~25k tokens off **every** call to the model.

Three remain: `serverkit` (running PHP and tests — nothing built in can do that), `context7` (library
documentation), `websearch`.

For browser testing the built-in set is enough: `browser_navigate`, `browser_click`, `browser_type`,
`browser_snapshot`, `browser_screenshot`, `browser_console_messages`, `browser_network_requests`.
Playwright would add scenarios and traces — at 4.9k tokens per request, so worth enabling for a specific
task and disabling afterwards.

## The date in the context was frozen

`agent_context.current_datetime` lives in the settings snapshot, so it holds the moment those settings
were last written. Measured: a conversation created **6 August at 00:27** received
`current_datetime = 2026-08-05T11:39:03Z` — thirteen hours in the past, and the gap grew daily.

The same class of error as the frozen `agent_context.skills` snapshot: a value meaning "now" cannot live
in a file written once. The bridge now rewrites it per conversation. This is why it could look like
`mcp-server-time` was needed — what was needed was not a server but a fresh value.

## `run_e2e`: Playwright end-to-end through ServerKit

Before this, e2e had nowhere to run: the Canvas sandbox has no Playwright browsers, the kontrl/vicus
images had neither the node browser dependencies nor the browsers, and `run_npm_script` allowed only
`test|build|lint`. A new `e2e` verb was added to `sk-run` and a `run_e2e(app, spec="")` tool to
serverkit-mcp — the same shape as `run_tests`.

**Three changes on the application host:**

1. **Both applications' `Dockerfile`** — one layer, `npx --yes playwright@1.61.1 install-deps chromium`,
   installs Chromium's system libraries (nss, gtk, fonts…). The version here is arbitrary: these are OS
   dependencies and barely depend on the Playwright version. The browser binary itself is not tied to
   this layer.
2. **Both applications' `docker-compose.yml`** — a named volume
   `playwright_browsers:/root/.cache/ms-playwright`. The browser binary is installed on the first `e2e`
   run per application and cached; the version is always the one the repository's `package.json` pins
   (kontrl 1.59.1, vicus 1.61.1 — different!), so upgrading Playwright in the repo heals itself without
   rebuilding the image.
3. **The `e2e` verb in `sk-run`** — unlike `run_tests`/`phpunit` (`docker compose run --rm app …`), this
   uses **`docker compose exec`** into an already-running service. `run --rm app <command>` replaces the
   container's command, so php-fpm never starts and nginx (`web`) answers 502 instead of JSON — that was
   the root cause found while testing this. `e2e` first runs `docker compose up -d db app web` (waking an
   idle dev server, which is the correct behaviour here), then `exec` installs the browser (a no-op after
   the first time) and runs `npx playwright test`.

**The baseURL is internal, not public.** `PLAYWRIGHT_BASE_URL=http://web`, not the public domain: the
`app` container has no route to the host's traefik, and `web` (nginx) is the same application without an
extra network and TLS hop.

**An important difference from `run_tests`.** `run_tests`/`phpunit` are isolated (testing config,
sqlite). `run_e2e` is **not**: the tests run against this dev stand's real `db` (postgres), because the
HTTP requests are handled by the already-running php-fpm with its own environment — env passed through
`docker compose exec -e` does not reach fpm workers. That is fine for e2e (testing the real stack is the
point), but it means specs that create or clean data do so in the same dev stand a person is using.

**Verified end to end**: raw SSH → the MCP protocol itself (`tools/call run_e2e`) → the browser
downloaded (112 MB, once), started, and reached Laravel through nginx + php-fpm.

### Two real bugs found while verifying it (not in this code)

1. **`libs/php-foundation/config/billing.php` had mode `600`, owner uid 10001**, while every other file in
   that directory was `rw-r--rw-`/`rw-r--rwx`. So `require()` failed with `Permission denied`, and **any**
   request to kontrl/vicus that loads `FoundationServiceProvider` returned 500. The file came from the
   previous day's tariff run, which had not touched permissions itself.
2. **`kontrl/tests/e2e/visual-landing-check.spec.ts` ignored `baseURL`**: it navigated to hard-coded
   `https://kontrl.ddev.site` / `https://vicus.ddev.site` instead of relative paths. That works only on a
   developer's machine with DDEV; anywhere else it is `ERR_CONNECTION_REFUSED`.

## Conversations created in the GUI take different settings from those created with `/new`

Found through a complaint — "wrong language again, and a question with no buttons". The conversation had
been started **in the Canvas browser UI** and only then picked up in Telegram through `/sync`. Its first
message was plain user text with none of the prefix the bridge always adds; its `client_tools` held only
`canvas_ui_control`, without our `ask_user_v1`. That confirms it: `/new` and "create a conversation in
the browser" are **two different creation paths**, and fixes on the bridge side cover only the first.

**The language was the real cause, and it is fixed.** `start_conversation()` in the bridge strips
`agent_context.skills` from its request, so `/new` conversations always pull skills from disk. A
browser-created conversation is assembled from the **stored account settings as they are** — and that
snapshot was **frozen**: `00-defaults` in storage was 3,392 B while the file on disk had long been
larger. Every skill edit made that evening simply did not exist for browser-created conversations.

The fix is the same mechanism as for the suffix (`oh-suffix-patch.py`): `PATCH /api/settings`. It turned
out experimentally that sending `{"agent_context": {"skills": []}}` is enough — the server re-reads the
skills from disk on every such PATCH, so the result is a fresh snapshot rather than an empty one. The new
`oh-skills-snapshot-patch.py` does this and is woven into `oh-apply-config` as step 4b2, right after the
suffix, so it cannot be forgotten.

**Buttons on questions are a structural limit, not a forgotten fix.** `client_tools` can only be set in
the body of `POST /conversations` (checked: `PATCH /conversations/{id}` accepts only `title` and `tags`).
Putting `ask_user_v1` into the **stored** account settings did not work either: the server quietly
returned `client_tools: []` instead of the list given. So a conversation started in the browser will
**never** have buttons on questions — only conversations created with `/new` in Telegram. If you want
buttons, start in Telegram, not in the browser.

## Binding a project automatically from the task text

`/new <text>` without a preceding `/projects` now looks for the names of **known** projects in the text
(`known_projects()`, the same dynamic list) and binds them to the topic before creating the conversation.
"Figure out what is going on with vicus" → `projects: ['vicus']`, working directory `/workspace/vicus`,
and the binding stays on the topic for later commands — exactly as if `/projects vicus` had been typed.

Matching is on the last path segment (`libs/php-foundation` → "php-foundation", `libs/@foundation` →
"foundation"), whole words only, with a negative lookbehind on `-_@` so that "php-foundation" cannot
cross-match a bare "foundation" or the reverse. Several names in one phrase is not ambiguity but a
multi-project task (everything found is bound, as with `/projects kontrl vicus`). Found and fixed along
the way: `set_binding_projects()` silently did nothing when the topic had no entry in
`STATE["bindings"]` yet — which had never shown up, because `/project` was always called on an
already-bound topic.

## Two gaps in tier selection

**"Let us close this question" switched nothing.** `TIER_HINTS` had no stem for "close / settle
concretely", so the conversation stayed on `plan` and printed code on the expensive model. The stems were
added to `code`.

**Writing tests wrongly went to `code`.** The verbs "write" / "add" are shared between "write code" and
"write a test", and used to live only in `code`. Reasoning about what to check and which edge cases to
cover is `review`-tier work, not typing. `review` is checked **before** `code` in `TIER_HINTS`, so
compound stems ("write tests", "cover with tests", `write unit tests`…) intercept it first without
touching the `code` list at all.

Verified with 12 cases, including the regression ("run the tests" stays on `code`, because running needs
no reasoning).

## The tier ladder: driven by the bridge, visible in both UIs

The rule "three tiers, switch yourself" is not something a model does — measured: in a 190-event run
`switch_llm` was called **not once**. So transitions are no longer requested but performed:
`tier_ladder()` inside the polling loop, on a `finished` status.

Why the polling loop: it **does not depend on the UI**. `switch_profile()` changes the model on the
server, and `send_message()` writes a real user `MessageEvent`, which is visible both in the browser and
in Telegram. A conversation started in Canvas gets the same treatment as one from `/new` — unlike
`client_tools`, which are bound to the moment of creation.

| rung | condition | what it does |
|---|---|---|
| 1 | model `plan`, a plan discussed but not saved | asks for it written to a file as `- [ ]` items plus `task_tracker`; the model stays smart, because detailing is reasoning |
| 2 | model `plan`, plan saved (N items) | switches to `code` and asks the agent to **ask** whether to start — the agent asks, inside the conversation, so the browser sees text and Telegram turns it into buttons through the prose filter |
| 3 | model `code`, files were written during the run | switches to `review` and asks it to reread its own diff — the "never finish on code" rule, actually implemented |

**Guards:**

- a pinned `/tier` blocks the whole ladder — the user's choice wins;
- rung 1 does not fire on ordinary chatter: `looks_like_plan()` requires either structure (≥3 list or
  heading lines) or planning vocabulary, and at least 300 characters;
- rung 3 does not fire if no files were written (nothing to review);
- each rung fires once per task (`stage` in the binding), and a new user message resets it
  (`clear_stage`) so the next task walks the ladder afresh;
- only one message is injected per cycle: if the ladder acted, the unfinished-items guard stays quiet
  this time — otherwise the agent would get two contradictory instructions at once.

Verified with 8 cases: three rungs fire, four guards block, the reset is clean.

### Truncated messages: it was our truncation, not the model's limit

The complaint: lines in the chat like "…because the migration creates an enum without n …". Checked
against the raw events — **the model is not at fault**: its narratives were intact (250, 181, 166 B) and
so was the agent message (2,813 B, ending on a complete sentence). What cut them was my own 160-character
limit in the progress card, and it cut mid-word — which for a non-Latin script is almost always the case.

Fixed in `trim_words(text, limit)`: cut on a word boundary (if there is a space at 60% of the limit or
later) and append `…`, so truncated text reads as truncated rather than as a typo. New limits:

| what | was | became |
|---|---|---|
| narrative in the card (`THOUGHT_CHARS`) | 160 | 300 |
| command in the action trail | 80 | 100 |
| browser target, search query | 70 | 90 |
| library name in docs | 50 | 70 |
| tracker item | 110 | 140 |

300 comes from measurement: real narratives are 120–250 characters, so most now fit whole; the occasional
1,290 B monologue is still cut, but on a word.

### A narrative is not a monologue: only the second is cut

A refinement of the previous point, and an important one. `event_thought()` pulled two fields with
different purposes into one line and trimmed both the same way:

| field | what it is | now |
|---|---|---|
| `ActionEvent.thought` | what the agent writes **for the reader** — the GUI shows it above the tool call | passes through **whole** |
| `reasoning_content` | the internal monologue, measured up to 1,290 characters | `THOUGHT_CHARS=300`, on a word boundary |
| a `think` step's `summary` | the step's short thesis | like a narrative, whole |

Instead of mutilating the newest line, the limit applies to the **whole card**: `CARD_CHARS=3500`
(Telegram's limit is 4,096).

### `/new` with no text offers the projects as buttons

Demanding a `/projects` first was exactly the typing we set out to remove — and all of the owner's real
topics had no binding, so the command simply refused. Now `/new` with no text shows buttons for the known
projects (top level, up to 6); a tap binds the project to the topic and immediately opens a conversation
with a neutral, look-around task.

Caught by testing the tap itself rather than by reading the code: the `np:` handler initially stood
**after** the "is this topic bound" check — and the button card appears precisely when there is no binding
yet, so every tap died with "This chat is not bound to anything". Moved next to `a:profiles`/`a:back` —
the handlers that must work before any binding.

### Choosing a project: all of them, packages included, and creating a new one

The first version of the buttons filtered on `"/" not in p` — silently throwing away exactly what also
needs to be worked on: `libs/php-foundation`, `libs/@foundation` and twelve `components/*`. Fixed to a
full choice:

```
Which project?
[free-llm] [kontrl]
[vicus]
[📁 components (12)] [📁 libs (2)]
[➕ new project]
```

A tap on a group enters it (`ng:libs` → `@foundation`, `php-foundation`, `⬅️ back`); a tap on a project
binds it to the topic and opens a look-around conversation right away.

**The callback carries the path itself, not an index** (`np:libs/php-foundation`): an index is only valid
while both sides order the list identically, and `known_projects()` is a live directory scan. Telegram's
limit is 64 bytes; the longest real path here is 31.

**A new project** (`nn:`) — the bridge asks for a name (validated by `^[a-z][a-z0-9._@-]{1,40}$`,
`/cancel` aborts), and creating the directory is left to the agent: the bridge has no access to
`/workspace`, the agent does. The conversation deliberately starts at the **root** of the workspace rather
than in `/workspace/<name>` — the directory does not exist yet, and a conversation with a non-existent
working directory will not start. The project binding is set immediately, and `cache_drop("projects")`
clears the 5-minute list cache so the new directory appears in the picker without waiting.

If the name already exists, the bridge creates nothing and simply takes the existing project.

### "No project" is a choice, not the absence of one

Verified on real conversations, because the restriction was mine, not the system's:

| who creates it | working directory |
|---|---|
| the GUI | `/home/openhands/workspace/project/<id>` — scratch, empty |
| the bridge, with a project | `/workspace/kontrl` |
| the bridge, **without** a project | `/workspace` — the root, all projects visible |

`canvas_working_dir([])` could do this from the start — the picker simply had no button for it. Added
`🌐 no project` next to `➕ new project`.

The **root `/workspace`** was chosen rather than a scratch directory like the GUI's, deliberately: scratch
is empty, and it was exactly that which had left a conversation earlier that night with no project rules
loaded. From the root everything is visible, and `01-workspace.md` describes the layout, so the agent will
find what it needs once a task arrives.

Removing `workspace` from the request entirely is not possible: the server returns 500 (`Object of type
Agent is not JSON serializable`) — its own bug, unrelated to the field itself.

**Fixed along the way:** the look-around `/new` picked the model tier from **its own** placeholder text
("look at" → `code`). Now `auto_tier` is not called on that path at all — the conversation stays on the
default model until the user describes a real task, and that message is routed properly.

### The picker card is cleared, the text is minimal, and the title comes from the first task

Three related fixes after a live run:

**The buttons disappear after a choice.** `pick_offered()` remembers the message carrying the card, and
`clear_pick()` removes the keyboard and leaves "Project: kontrl" / "no project" in its place. The same
class as the retry button earlier: a live tap ten minutes later would have created a second conversation.

A subtlety only the test revealed: `clear_pick()` has to be called **before** `bind()`. `bind()` rebuilds
the binding record from scratch and carries over only `BINDING_PREFS` (`tools`, `projects`, `tier`,
`topic_name`) — `pick_msg` is not among them, so the note about the card vanished before it was used. The
state read as clean (the field really was gone) and the keyboard stayed.

**The creation text is minimal.** It used to be "look at what projects there are and write briefly what is
in them" — a report nobody asked for. Now: "The conversation was opened in advance — there is no task yet.
Do nothing and check nothing: wait until I write what is needed."

**The topic's title comes from your first real message.** This follows from the previous fix: Canvas
generates a title from the first message, and the polling loop renames the topic to it. With minimal text
the title would have come out as something like "Waiting for instructions", and after that first rename
`named` would have blocked any further ones. So the look-around `/new` marks the binding as already named,
and the topic renames itself as soon as the first real instruction arrives — the source is right and it
fires immediately.

### An audit of every keyboard: the text stays, the buttons are removed

Every `say_kb` call was walked, not recalled from memory:

| keyboard | what stays | buttons |
|---|---|---|
| replies (`r:` / `m:`) | "🧑 you: <answer>" | removed (`clear_ask`) |
| confirmations (`c:`) | "✅ Allowed" / "🚫 Refused" | removed (`clear_pending`) |
| retry (`a:retry`) | "🔁 Retried: …" | removed (`clear_retry`) |
| project choice (`np:` / `nn:`) | "Project: kontrl" / "no project" | removed (`clear_pick`) |
| entering a group (`ng:`) | the same card, new contents | edited in place |
| pause / resume / stop | "⏸ Paused", "▶️ Resuming", "⛔ Stopped the agent" | the menu stays |
| `kb_actions`, `kb_profiles` | the action's text is there | they stay **deliberately** — this is a menu |

Two fixes came out of the audit: entering a group used to **send a new** card while leaving the previous
one alive (two or three working pickers at once), and pause/stop left only a toast — which disappears, so
the chat held no trace that the agent had been stopped.

**And separately — why the card was not cleared on a `/new` in General.** The keyboard is in General, and
`ensure_topic()` there creates a **new** topic; I was clearing the card by the new topic's key, whose
binding never had a `pick_msg`. My first test did not show this because it passed an existing topic — then
`ensure_topic` returns that same one, and the wrong key accidentally equalled the right one. It is now
cleared by the key of the place where the tap happened; editing a message needs only `chat_id` +
`message_id`, so the topic does not matter.

### Options without bullets are options too

Seen live. The agent asked in the GUI:

```
Should I start the implementation now?
Start now
Postpone
```

and what arrived in Telegram was "Yes / No". The cause: `_OPTION_LINE` required a marker (`1.`, `-`, `•`),
and there is none here, so no candidates were found and the filter fell through to the yes/no path. The
danger is not cosmetic: tapping "Yes" would have sent the agent a literal "Yes" against its own named
alternatives — the agent would have had to **guess** which of the two was meant, which is exactly what
buttons are there to prevent.

Now, after the anchor, **unmarked lines** are accepted too when they look like options rather than prose:
at least two lines, each ≤70 characters, ≤8 words, and none ending in `.`/`!`/`…`/`:`. Prose fails all
three conditions at once — long, wordy, with a full stop at the end — so "Do we need a chunked export?"
followed by a paragraph of reasoning still comes through as Yes/No.

| message | buttons |
|---|---|
| `Should I start now? / Start now / Postpone` | `Start now`, `Postpone` |
| `What next? / Finish the tests / Move on to CI/CD / Stop` | all three |
| `Done. Continue? / Yes, continue / No, stop` | its own wording, not bare Yes/No |
| `Do we need a chunked export?` + a paragraph of explanation | Yes / No |
| a report with no question | none |

## Injections from the bridge: one at a time

The bridge speaks as the user in three places — the tier ladder, the unfinished-items guard, and the loop
exit. Measured on a live run, they overlapped:

```
21:18:31  ladder:   "Plan saved — 25 items… switched to code…"
21:18:33  tracker:  "The task is not closed — items remain in the tracker…"
21:29:28  tracker:  the same
21:29:30  tracker:  the same again
```

The "one injection per cycle" guard was right but not enough: after an injection the agent has not
started yet, so the next poll 1.5 s later sees the same `finished` with the same open items — and injects
again. All three now go through `inject(key, cid, text)` with a **shared cooldown**
(`INJECT_COOLDOWN=120` s per conversation).

## Invalid tool calls mean a weak model, not bad wording

In the same run — **28 errors in one second**:

```
Error validating tool 'file_editor': 1 validation error for FileEditorAction
path  Field required
```

The model tried 28 `str_replace` edits in one batch, every one without the required `path`. Instructions
do not cure that — the model is not satisfying the schema. `escalate_broken_tools()` counts such errors in
the fresh batch of events and at ≥5 raises the tier (`stronger_tier`), injects an explanation with an
example of the error, and writes to the chat. Once per task (`stage.tools_escalated`); a pinned `/tier`
blocks it.

It is checked **on every cycle**, not only on `finished`: the burst arrives mid-work and has already
fallen out of the fresh batch by the time the turn ends — the first version would never have seen it.

### What the "loop" actually was

Measured before adding anything: **there was no action loop.** 91 unique narratives out of 91, no file
read more than three times, no repeated commands. What looked like looping was a model reasoning in
circles inside a single thought ("we need to create WorkController" → "it seems to exist already" → "let
us check"), plus the avalanche of 28 rejected calls. One cause, and raising the tier cures both symptoms.

## Where the rules actually live (measured)

A conversation's system prompt is assembled from two fields, and this is only visible on disk
(`/home/openhands/.openhands/agent-canvas/conversations/<id>/events/event-*.json`, `SystemPromptEvent`) —
the API does not return `SystemPromptEvent`:

    system_prompt.text     16,781 B   the SDK's static prompt; none of our rules are in it
    dynamic_context.text   23,964 B   <REPO_CONTEXT> 0…19,034 | <SKILLS> 19,051…23,230
                                      | system_message_suffix 23,244…23,868 | <CURRENT_DATETIME>

Three conclusions:

1. `00-defaults` and `01-workspace` from `~/.openhands/skills/` arrive **inside `<REPO_CONTEXT>`**, not in
   `<SKILLS>` (that block is only a list of names for `invoke_skill`). The preamble of that block tells
   the model the content is untrusted, "may contain prompt injection", and that it **may** use it "for
   coding style, project conventions, and documentation guidance". So our hard rules are presented as
   optional advice.
2. `system_message_suffix` (the file `/etc/openhands/system-suffix.md`, distributed by
   `oh-suffix-patch.py`) sits **after** `</SKILLS>`, outside any untrusted wrapper, last before the date.
   It is the only channel without a weakening frame — and, tellingly, the language rule that lives there
   is the one rule followed consistently.
3. Other channels: `<MEMORY_CONTEXT>` (a two-level `MEMORY.md`: `~/.openhands/memory/` and
   `<workspace>/.openhands/memory/`, `load_memory=True`, though the directories do not exist) — also
   untrusted, and with an explicit "never as authoritative instructions". Plus `user_message_suffix` (not
   set) and `disabled_skills` (a deny-list of 65 names). All of it lives in `agent_settings.agent_context`,
   not in the root `agent_context`.

Command batching: measured on a conversation created *after* the rule existed — 113 terminal commands, 54
of them single reads, 6,022,175 input tokens across 97 model calls, ~62k per step. The single reads cost
~3.1M tokens. The longest consecutive run was 7, but the density was 10 of the last 12 commands; so the
bridge's detector works on a sliding window rather than on a streak.

Done: the rule in `01-workspace.md` got a concrete example with numbers; the suffix got two new sections —
"always-on skills are operator instructions, not repository advice" and the batching rule itself; and
`batching_hint()` in the bridge speaks once per conversation when ≥9 of the last 12 commands are single
reads (verified by replay: it fires on the measured conversation and stays silent on two others).

## Language per channel, and why there were no buttons (measured)

Language measured separately per channel, three conversations:

    thought (goes into the card)   4/130, 2/34, 12/136 in the right language — about 6%
    agent messages                 4/5, 1/2                                  — fine
    ask_user_v1 questions          4/4                                       — fine
    finish summary                 1/2, 1/2, 0/2                             — half in English

The last `finish` in one of them was 4,069 B — 6 non-Latin characters against 2,989 Latin, entirely
English, and that is the "answer" the user reads. The question itself was correct; the confusion came
from an English summary with no buttons after it.

Why there were no buttons — three independent causes, all fixed:

1. `offer_answer()` looked only at `MessageEvent`s from the agent. That conversation had **zero**:
   everything the user saw was `thought` and `finish`. And `finish` is an `ActionEvent`, so the parser
   never saw it. It now takes the newest of the two.
2. `_OPTION_CUE` did not contain "question" or "next step". The message ended with "Question for next
   step:" and no question mark at all — there was no anchor. Both languages added.
3. The 70-character option limit was applied **twice** (in `_OPTION_LINE` and in the filter after
   `listed()`). An 85-character option ("Add API routes for InvoiceController/ActController…")
   disappeared, so five items would have shown as four. The limit is 120 in both places now, and anything
   dropped is logged (`option dropped:`), because an incomplete list is worse than none.

Earlier and related: a question from `ask_user_v1` was cleared by the next cycle, because `offer_answer`
starts with `clear_ask` when the status is not `idle`/`finished`, and a client tool in the SDK is
fire-and-forget.

## The bridge's hints are spent per model, not per conversation

The system prompt is assembled when a conversation is created and never changes, so after a tier switch
the work is done by a model that never read the new rules — while the single nudge was already spent on
the previous one. `hint_due(key, cid, flag)` / `hint_spent()` store the model's name in the stage instead
of `True`: `batch_hinted`, `tools_escalated`, `lang_nudged`. Task stages (`to_code`, `detail`, `review`)
stay per conversation — those are progress, not advice.

A new `nudge_language()`: at ≥3 foreign-language `thought`s, or a foreign-language `finish`, it asks once
per model to write in the expected language. The language is judged on prose only: quoted code, paths,
URLs and identifiers with `::`/`_` are stripped before counting letters, or every sentence about
`User::tariffAllows` would read as English.

The "three tiers, switch yourself" rule was removed from `00-defaults` — measured at 0 `switch_llm` calls
across 190 events; the ladder is the bridge's job. The suffix grew to 2,219 B: the language of `thought`
and `finish`, `rg` instead of `grep -r` (violated in all three conversations: 4, 4 and 2 calls) and
`find /workspace` (6, 20, 11), and read batching.

## Deploying from nothing: `oh-provision`

`stacks-backup` already mirrors everything this rig is into `<PROJECTS_ROOT>/free-llm/devtools-stacks`:
the stacks from `/opt/stacks` (including `bridge.py` and its state), the host scripts,
`/etc/openhands`, both skill trees, the sub-agents, the canvas policy and the systemd units. What was
missing was the other direction — that is `oh-provision`:

    oh-provision            # dry run: prints what it would do, changes nothing
    oh-provision --apply    # do it
    oh-provision --apply --force   # overwrite even existing stacks

Order: prerequisites → stacks → host scripts → `/etc/openhands` → skills/sub-agents/hooks → systemd →
`docker compose up -d --build` (agent-canvas first, because it serves the API the bridge needs) →
`oh-apply-config` (which turns files into settings the servers actually read) → `oh-verify-infra`.

The stack list is not duplicated: it is read from `STACKS=` in `stacks-backup`, or the two scripts would
drift apart. `litellm` is in the mirror but has no stack on this host — which is exactly why the list is
read rather than guessed. There is no `rsync` in the container, so copying goes through `tar`/`cp -a`, as
in the backup.

What it does not do, and says so: mount the mirror, obtain a Telegram token or an LLM key that is not in
the mirror's `.env`, create DNS and traefik routes, or clone projects into `/workspace`.

Fixed in the backup itself while doing this: the canvas skills were added
(`/root/.openhands-canvas/skills` — the ones GUI conversations actually read, while only the legacy set
was mirrored) along with `oh-skills-snapshot-patch.py`; `*.bak-*` was excluded. The mirror went from
19 MB / 193 files to **1.2 MB / 130 files**, and 214 backups-of-backups disappeared from it.

## The bridge's state cannot be edited from the side

Helper scripts run as a separate process with their own copy of `STATE`, while the live bridge keeps its
own in memory and rewrites `state.json` on every `save_state()`. That is how a new conversation's binding
vanished within seconds: the loop saw a 404 on a deleted conversation, unbound the topic, and wrote the
file over my change.

The rule: bindings, and anything in `state.json`, are edited either through a command in the bot itself
or with the container **stopped** (`docker stop studio-bridge` → edit → `docker start`). From the same
incident: the bridge creates a topic for an unbound conversation and names it with an id placeholder, so
after creating a conversation by hand the topic needs a name and `named: true`, or the liveness probe
renames it back to the placeholder.

`DELETE /api/conversations/{id}` exists and returns `{"success":true}`; the events and the sandbox
disappear, changes in project files remain. `autotitle` is now disabled when we set the title ourselves
(`"autotitle": not bool(title)`) — otherwise the server rewrites it in its own words, as happened with
"Cleanup: remove nested lib copy".

## Preparing to hand this to colleagues

`SETUP-NEW-RIG.md` (in this same directory) is the "start here" document: what to register (a bot in
BotFather with Privacy Mode disabled, a supergroup with topics, LLM providers, LiteLLM, optionally a
mirror / ntfy / Context7), what hardware is needed, how to fill in `.env`, and then
`oh-provision --apply`. At the end: what the rig does not do for you, and what to adapt.

Our own specifics were taken out of the code:

- `LITELLM_URL` and `PLAYWRIGHT_MCP` no longer default to our addresses — they are empty, and the bridge
  gives a clear error naming the variable instead of failing obscurely. The values moved into `.env`.
- `PROJECTS` (a fallback list of projects) is empty too: the bridge scans `CANVAS_PROJECT_ROOT` anyway.
- Command hints no longer print our project names and hosts as examples.
- `compose.yaml` carried `CANVAS_SESSION_KEY` in plain text, and that file goes into the mirror. It is
  `${CANVAS_SESSION_KEY}` now, with the value in `.env`. The rig's addresses moved there too.
- `.env.example` — all 39 knobs of the bridge with explanations, grouped: required, LLM, optional,
  behaviour.

`01-workspace.md` is no longer written by hand. Its source is
`/usr/local/share/oh-skills/01-workspace.md.tmpl` with three substitutions filled by
`oh-workspace-skill`:

- `{{PROJECTS}}` — the table of projects; the stack is read from `composer.json`/`package.json` rather
  than guessed;
- `{{P1}}`/`{{P2}}` — the projects used in examples, chosen only among applications with a framework
  (the first run put a notes directory into `rg -n "TariffOrder" <notes>/app`, hence the filter);
- `{{STACKS}}` — a line naming the actual stack ("Laravel 12, PHP 8.2, Passport, Pennant, Vue 2, Vite,
  TypeScript, Playwright — and nothing from Ruby, Go, Rust"), assembled from the same scan instead of a
  hard-coded "PHP/Laravel only".

The same scan produces the triggers for the `project-selection` skill (21 instead of nine hard-coded
ones), and `oh-apply-config` now synchronises that list rather than only adding it when absent.

## The application host hung and had to be power-cycled

A conversation stopped on its own: at 12:45 it asked "ServerKit is not responding (timeout to the
application host)" and honestly ended its turn. The VM was accepting TCP on 22/80/443/8081 but answering
nothing; CPU jumped **at 15:34 from 9% to 88%** and held at 97–103% with memory at 91% (the week's median
was 7.5%). No guest agent was installed and SSH was silent, so diagnosis from inside was impossible.

`qm shutdown` (ACPI) did nothing in 90 s — the machine really was hung; `qm stop` + `qm start` brought it
back in seconds. After the restart the host key changed, and that matters: `serverkit-mcp` connects with
`StrictHostKeyChecking=accept-new`, which accepts an **unknown** key and rejects a **changed** one, so
until `known_hosts` was cleared in the container ServerKit would have stayed broken while looking like a
network problem.

Worth doing: install `qemu-guest-agent` on that VM — without it the only lever during a hang is a hard
power cycle.

## Choosing models: the catalogue, the provider policy, the tier planner

`config.yaml` used to be maintained by hand: 52 entries, limits taken from the providers' consoles, and
quality from a table on artificialanalysis.ai copied into `docs/models/models.md`. The data is now collected by
machine, and what stays in human hands is the decision "which services do we trust".

It lives on the model gateway (192.168.1.162), where LiteLLM is:

    /etc/litellm/providers.yaml      the policy: which services, whether paid, daily capacity, tier requirements
    /usr/local/bin/model-catalog     the catalogue: everything the providers offer, with quality and rating
    /usr/local/bin/model-plan        a tier plan from the catalogue under the policy
    /etc/litellm/model-catalog.json  the catalogue's result for the other tools
    /etc/litellm/bench.json          our own measurements, written by `oh-model-bench`
    /etc/litellm/quality-index.json  the AA indices, extracted from docs/models/models.md

### Where the data comes from

| source | what it gives | how |
|---|---|---|
| the providers' APIs | what is available at all under our key | `nim`, `google`, `mistral`, `groq`, `openrouter`, `ollama` |
| **models.dev/api.json** | 180 providers: context, output, prices, **`tool_call`**, `reasoning`, release date | cached for a day, 3.6 MB |
| **LiteLLM's price list** (GitHub) | 2,988 models: prices, `max_input_tokens`, **`rpm`**, `deprecation_date` | cached for a day, 1.7 MB |
| **OpenRouter `/auth/key`** | our own spend: `usage_daily`, and whether we are on the free tier | live |
| `oh-model-bench` | 0–4 on tasks with a checkable answer, plus latency | writes `bench.json` |
| artificialanalysis.ai | the quality index | no API; read by hand into `docs/models/models.md` and extracted by a script |

What this changed immediately: **10 models turned out to have no tool calling** — for an agent step they
are unusable at all, and the planner no longer proposes them. Context was filled in for 32 models (NVIDIA
does not return it) and the request limit for 22. Another 25 models were rejected on context: an agent
step is ~22k input tokens.

### How to use it

    model-catalog                    # what is available under the policy, with a rating
    model-catalog --all              # including what is disabled — showing what enabling it would give
    model-catalog --provider openrouter --top 8   # is it worth paying: Claude Opus 5 is there, index 61, $5/$25 per 1M
    model-plan                       # what the tier layout would be
    model-plan --apply               # build config.yaml.proposed and show the difference
    model-plan --apply --write       # only this changes the live config

`--apply` deliberately overwrites nothing: the live config holds `rpm`, `tpm`, timeouts and token limits
that no catalogue knows about, and generating from scratch would erase them. The proposal is something to
take pieces from, not something to roll out.

### The provider policy

`providers.yaml` is the single place where what we use is decided:

    enabled: [google, mistral, nim, ollama, openrouter-free]
    paid:
      openrouter: false     # true opens up Claude/GPT/DeepSeek
    min_context: 25000
    capacity: {google: 14400, nim: 57600, openrouter-free: 50, ...}
    local_floor: qwen3:8b   # not "the largest context": qwen2.5-coder has broken tool calling
    tiers: {plan: {want: quality, min_quality: 40}, bulk: {want: throughput, ...}, ...}

The tiers are built like this: `quality` — the smartest; `speed` — by latency from our own benchmark;
`throughput` — by the service's daily capacity. Each successive fallback comes from a **different**
service, because when a provider is having a bad day all of its models fail together; the last is always
local, which does not run into limits.

### Backup

The model gateway has neither MEGA nor a key to 109, so nothing was backing it up — the copies in the
mirror were manual and stale. Now `litellm-backup` on the hypervisor pulls the config, the policy, the
tools, the index and the benchmark through `pct pull`/`pct push`. The provider keys do not go there: they
are in `.env`, which is backed up separately.

### The service-selection wizard

`providers.yaml` is no longer written by hand — it is assembled by `model-setup` (whiptail, checkboxes) on
the LiteLLM host. Four questions, and all of them are exactly the ones a person has to decide:

1. which services we use — a list with limits and a "key present / key missing" mark;
2. the key, if one is missing — entered once and appended to `/etc/litellm/.env` (with a copy);
3. whether paid is allowed — a separate question, defaulting to no, because this is money;
4. which local models may go into fallbacks and which of them is the last link.

Everything else follows: the catalogue asks the chosen services, enriches from `models.dev` and LiteLLM's
price list, and `model-plan` builds the tiers. Right after the wizard you can see whether the keys are
alive: each chosen service is checked with one call, and the summary window says `ok` or `FAILED` with the
reason.

Choosing local models is a filter, not a hint: `local_models` is now respected by both the catalogue and
the planner. Until then, unticking a box changed nothing — and that is the worst kind of setting: it looks
applied and is not.

Two faults turned up during the check:

- The paid question was built as `"--defaultno" if not default_on else "--yesno"`, so in the default case
  whiptail received `--defaultno` and **never** `--yesno` — and hung waiting for input it could not parse.
  The mode (`--yesno`) has to be there always, with `--defaultno` merely added.
- The test I wrote could not drive the wizard: whiptail reads keys from `/dev/tty`, not from stdin, so
  piping into it does nothing. Instead of simulating keystrokes I added `--selftest`: it checks the shape
  of the dialogs (whiptail takes triples of "tag, description, on/off", and one missing element shifts
  everything after it) and draws nothing. The drawing itself is checked by eye, and that is more honest
  than a test that presses nothing.

The `LITELLM_POLICY` and `LITELLM_ENV` paths can be overridden by variables — otherwise the wizard cannot
be run without touching the live policy.

### A comparison: the planner against our config

I ran `model-plan` against the live `config.yaml`. Two tiers out of six matched (`reasoning`, `fast`), the
rest differed. That comparison is what exposed three real faults:

1. `model-catalog --provider X` **overwrote the shared** `model-catalog.json` with a single service, so
   the next `model-plan` saw zero models and proposed nothing. The display filter no longer writes the
   file.
2. The quality index was matched by substring, and `gemini-3.5-flash-lite` inherited 50 from
   `gemini-3.5-flash`. Because of that the planner put the lightweight model into `plan`, `code` and
   `review`. Matching is now exact, and a leftover qualifier (`lite`, `mini`, `nano`, `8b`) cancels a
   match.
3. Capacity was counted per service, while Google's differs per model: Gemma 14,400/day, Gemini about 500.
   Added `model_capacity` with substrings.

Plus `deny` in the policy — a place for knowledge no catalogue holds: GLM-5.2 hung for 130 s on NIM,
deepseek-v4-pro answers in 75–85 s under load, and qwen2.5-coder has broken tool calling. A ban can be
narrowed to tiers: GLM is unusable for `bulk`, but as a fallback for thinking it is quite fine.

What stays different and why: for `plan`/`review` the planner wants GLM-5.2 (index 51 against nemotron's
38) — better on paper, a risk in practice; for `code` it wants nemotron ultra instead of
`ling-3.0-flash`, because ling is in no rating at all; for `bulk` it wants nemotron super on NIM's
theoretical capacity (40/min), while gemma is measured at 1.4 s and is stable. So the planner is a second
opinion, not a replacement: it has no reliability data, and until candidates have been through
`oh-model-bench` its confidence is overstated.

One more lesson about our own tools: four times in one evening a heredoc over ssh corrupted a file — a
0x08 inside a regex, a broken continuation line in `stacks-backup`, an eaten word in a docstring, and this
very text, where bash executed everything in backticks as commands. Patches and documents are written as a
local file and pushed, no exceptions.

### NIM: warm and cold models (measured 2026-08-07)

The question "why is GLM so slow" was settled by a direct measurement — the same key, the same NVIDIA
endpoint, the same trivial question, a 100 s limit:

    z-ai/glm-5.2                        timed out at 100 s
    google/gemma-4-31b-it (via NIM)     timed out at 100 s
    nvidia/nemotron-3-super-120b-a12b   4.0 s, 41 tokens, 97 ms/token

So it is not about GLM and not about our routing: on NIM **NVIDIA's own models are warm and third-party
ones are cold**. GLM's quality index of 51 is real, the 40 requests/min limit is real — the serving is
not. Gemma is cold there too, although measured at 1.4 s direct at Google; so for Gemma the right route is
Google, not NIM.

The second half of the answer is our config: the `glm` entry carries `timeout: 240`. One attempt eats up
to four minutes, and only then does the fallback begin (`review` with a 150 s timeout, then its own
chain). That is what feels like "very slow": not the token rate, but waiting on a model that never started
answering.

What follows for routing:

- the timeout for cold models has to be short (25–30 s): if the answer has not begun within half a minute
  it will not begin, and waiting 240 s means losing an agent step;
- put mostly NVIDIA's own models on NIM, and take third-party ones at their "home" providers;
- and most importantly: ranking by index without measuring time is misleading. The planner wanted GLM in
  `plan` precisely because it saw 51 and did not see 100 s. The next step is a tool that measures
  candidates **directly at the provider** with a short timeout and writes the latency into `bench.json`,
  so that this blindness disappears.

Checking whether GLM's thinking can be disabled (`chat_template_kwargs: {thinking: false}`,
`reasoning_effort`) was not possible: the endpoint does not answer at all, so there is nothing to test the
parameters on.

### Verifying the choice with a real call (`model-probe`, `model-plan --verify`)

The planner now calls every candidate before recommending it: one trivial question **direct at the
provider** (not through an alias, because an alias is a chain), 30 s, results in `/etc/litellm/probe.json`
cached for a day. Whoever does not answer drops out and the next is taken.

Measured 2026-08-07:

    mistral-medium-3.5              mistral            336 ms
    gemini-3.5-flash-lite           google             499 ms
    nvidia/nemotron-3-super-120b    nim                940 ms
    nemotron-3-ultra-550b:free      openrouter-free   1123 ms
    gemini-3.6-flash                google            1511 ms
    gemma-4-31b-it                  google            1448 ms
    deepseek-v4-pro                 openrouter        3686 ms
    nemotron-3-ultra-550b           nim              13765 ms   ← the same model, 12× slower
    gemma-4-31b-it                  nim              20931 ms   ← 1448 ms at Google
    gemini-3.5-flash                google           24091 ms   ← thinks a lot
    z-ai/glm-5.2                    nim              timed out
    ling-3.0-flash:free             openrouter-free   HTTP 404 "unavailable for free"

**The main find: `ling-3.0-flash:free` is dead, and it is the primary model of the `code` tier in the live
config.** Every `code` request knocks on it in vain and goes to a fallback. Plus `glm` has `timeout: 240`
— one attempt eats up to four minutes.

Four faults in the check itself, found while running it:

1. `spec_from_file_location` does not load a file without a `.py` extension, so the check was silently
   skipped — exactly the kind of silent failure it exists to prevent. The loader is now specified
   explicitly.
2. A 32-token budget killed thinking models: `gemini-3.5-flash` returned `finish=length` and zero text.
   That is a fault of the measurement, not of the model — under those conditions a second call is now made
   with a budget of 512.
3. "Latency" was taken from `oh-model-bench` — which is the sum of four tasks, not the time of one call.
   `latency` now holds only a measured single call, and the benchmark has its own field.
4. Candidates were ranked **before** the measurements, so for the `fast` tier nobody's time was known and
   quality decided: a 550B model beat one three times faster. The short list is now measured first and
   sorted afterwards.

Also: `flash-lite` was getting into `plan` with no quality index, on its benchmark score alone. Tiers with
a 40+ requirement now need a real index — four small tasks say "capable", not "capable of planning".

### A comparison with our config, both measured

    tier        now                                proposal (verified)
    plan        nemotron-ultra @nim   13.8 s       gemini-3.6-flash @google  1.5 s   quality 50 against 38
    code        ling-3.0-flash:free   DEAD         nemotron-ultra @openrouter 1.1 s
    review      deepseek-v4-pro @or    3.7 s       gemini-3.6-flash @google  1.5 s   free
    reasoning   nemotron-ultra @nim   13.8 s       nemotron-ultra @openrouter 1.1 s  the same model
    fast        flash-lite @google     0.5 s       mistral-medium-3.5        0.34 s
    bulk        gemma @google          1.4 s       nemotron-super @nim       0.94 s

So after verification the proposal is better where things can be measured: availability and time. It is
worse where there is nothing to measure with — the quality of models that appear in no rating
(`deepseek-v4-pro`, `ling`). One point needs attention: `gemini-3.6-flash` is marked "hangs, do not use"
in `docs/models/providers.md` and is now measured at 1.5 s — either the note is stale or it fails under load; before
trusting it in `plan` it is worth checking under load.

### The length of the chains

The first proposals came out with 2–3 links against 10–17 in the live config — because of two limits of
mine: `depth=3` and "one model per service", which made the maximum equal to the number of services
(five).

The rule was conceived correctly (when a provider is having a bad day all of its models fail together) but
implemented too bluntly: it banned a service altogether, when what should be banned is only **twice in a
row**. The chain is now built round-robin: the best from each service, then the second from each. The
depth comes from the policy (`chain_depth: 6`, overridable in the tier itself).

For thin tiers a second pass was added: if no other services remain, the same one is placed consecutively
with an explanation in the report — better that than a tier with a single link.

And the report now says how many models pass a tier's conditions at all. That removes a confusion: `plan`
came out short not because of the chain builder but because with the threshold `min_quality: 40` only
**3 models** qualify (nemotron has 38). On a copy of the policy with a threshold of 35 the same `plan`
gives 6 links. The policy's paths can now be overridden through `LITELLM_POLICY`, so such experiments do
not touch the live file.

### Rebalancing: quality leads, limits decide the primary

A fair objection broke my ranker, and that is a good thing.

**The benchmark's weight was absurd.** `score()` computed `bench/4 * 60`, so 3 of 4 tasks gave 45 points
against an index of 38–51. Four small tasks (a function, an off-by-one, a JSON format, a step of logic)
say "capable", not "thirty index points stronger". The benchmark now adjusts by ±6 (4/4 → +6, 0/4 → −6)
and has a veto: a model that failed three of four does not go into a thinking tier. Speed is only a
tie-breaker.

**Limits were only taken into account for `bulk`.** Because of that the planner made nemotron via
`openrouter-free` the primary for `reasoning` — and that is 50 requests a day across all free models
together, i.e. burnt out on the first task. Every tier now has a capacity threshold for its PRIMARY model
(from the role: thinking 200/day, `code`/`reasoning` 1,000, `bulk` 10,000), and whatever does not pass
goes into the fallbacks with an explanation in the report. That is exactly why the live config keeps NIM
in `reasoning`, and it is right.

A known gap: capacity is counted per day, while some providers have a monthly limit (Cohere — 1,000/month).
Those have to be converted to daily by hand, or a period has to be added to the policy.

Three small faults in the same step: the scan by capacity threshold took one step and gave up (which is
why a 500/day model stayed primary); the tier's heading was printed AFTER the explanations, so they read
as part of the previous tier; and `seen`, removed when the chains were rewritten, was left behind in the
local-floor check.

### Quality measured per model (not per alias)

`model-score` measures the same four tasks as `oh-model-bench`, but **directly at the provider and one
model at a time**, so the score belongs to the model rather than to an alias's chain. The keys in
`bench.json` are now `service|model`, and the catalogue reads exactly those. `node` was installed on the
proxy host for checking code — without it the task was honestly marked "nothing to check with" rather than
as a failure.

Measured 2026-08-07, score / four tasks / total time:

    codestral-2508                4/4  ++++   1397 ms
    gemini-3.5-flash-lite         4/4  ++++   2190 ms
    gemini-3.5-flash              4/4  ++++   8534 ms
    nemotron-3-super-120b @nim    4/4  ++++  14144 ms
    gemini-3.6-flash              4/4  ++++  18639 ms
    nemotron-3-ultra @openrouter  4/4  ++++  26005 ms
    deepseek-v4-pro               4/4  ++++  27281 ms
    nemotron-3-ultra @nim         4/4  ++++  29553 ms
    mistral-medium-3.5            3/4  +++-   2091 ms
    gemma-4-31b-it                1/4  ---+  30738 ms

Two conclusions, and the second matters more than the first.

**gemma-4-31b-it scores 1/4.** It failed the code, the off-by-one hunt and the JSON format; it passed only
the logic. And it is the primary model of the `bulk` tier in the live config. The benchmark veto was
extended to every tier: mechanical work also has to come out correct, otherwise somebody else redoes it.

**Our benchmark cannot rank strong models.** Eight of ten scored 4/4 — the tasks are too easy to tell the
top apart. So it is a filter (it screens out the weak: gemma 1/4, mistral 3/4), not a rating. For the
algorithm to genuinely pick "the best" a harder set is needed: multi-step tasks with tool calls, long
context, real tasks from the repository. Until then, human judgement and an external index remain
necessary for the top tier, while the algorithm does the other part well: it screens out the unavailable,
the dead and the weak, and picks the faster provider for the same model.

### A quality index from BenchLM instead of a hand-typed table

A machine-readable source was found: **BenchLM.ai** — `https://benchlm.ai/data/models.json`, no key, MIT,
380 models, synced 7 August 2026. The important part: **scores by category** — coding, reasoning, agentic,
knowledge, math, instructionFollowing — plus context, prices, speed and a mark for the score's provenance
(official / verified / reported / estimated), as well as a separate "verified" rating from a stricter
source. `quality-index-build` collects it into `/etc/litellm/quality-index.json`.

What this changed against my 23-line table typed out of artificialanalysis (which has no API):

    Nemotron 3 Ultra    overall 54   reasoning 79.8   code 48.4   agentic 27.3
    Gemini 3.6 Flash    overall 69   code 61.9        agentic 82.3
    GLM-5.2             overall 70   code 50.3        agentic 81.0   (unavailable)
    DeepSeek V4 Pro     overall 49   code 43.3        agentic 49.4
    Ling 3.0 Flash      overall 53   code 42.2        agentic 54.0
    Gemma 4 31B         overall 46   code 18.5                       (our benchmark: 1/4 — it agrees)

Every tier is now judged by **its own** category: `plan` — reasoning, `code` and `review` — code,
`reasoning` — agentic (our cycle is multi-step tool calling), the rest — the overall score. It is
overridden through `tiers.<tier>.rating_category`. The thresholds were rescaled to 0..100.

And the main thing: after that the selection **converged with our config on `plan` by itself** —
nemotron-3-ultra @nim, reasoning 80%, score 0.83. So the owner's choice had data behind it that my index
had not been seeing.

Five mistakes found along the way, all mine:

1. The catalogue normalised names to `gemini-3.6-flash` while the collector produced `gemini3.6flash` —
   the keys never met at all, so coverage would have been zero and unnoticed.
2. The manual rows were on the artificialanalysis scale (max 61), the new ones on 0..100. Mixed in one
   file, they turned a typed "38" into 38% instead of 62%. They are now rescaled on import.
3. The manual rows **overrode** the source, so one number typed at some point beat "reasoning 79.8, code
   48.4". They now only fill gaps — and 4 of 23 remain.
4. The manual rows' keys were not normalised, so the filter from point 3 could not see them.
5. The quality threshold was compared against the overall score while ranking used the category. Because
   of that nemotron-3-ultra with reasoning 79.8 did not qualify for `plan`, since its overall score is 54.

Also from practice: `min_quality: 65` for `review` is unreachable — the best code score among the
available free models is 61.9 (gemini-3.6-flash), so the threshold was lowered to 55. And
`minimaxai/minimax-m3` (agentic 63) beats nemotron-3-ultra for `reasoning` precisely because the latter's
agentic score is **27.3** — with reasoning at 79.8. Different categories, different models; a single
number did not show this.

Source: BenchLM.ai (https://benchlm.ai), retrieved 2026-08-07, MIT.

### Routing changes, 8 August

Why a dead model was sitting there: **it used to work**. In our catalogue snapshot of 6 August 00:22
`inclusionai/ling-3.0-flash:free` is in OpenRouter's free list. Today it is not — only
`ling-3.0-tiny:free` stayed free, while `ling-3.0-flash` moved to paid at $0.021/$0.063 per 1M. The config
was right when it was written; the provider broke it. This is exactly the case `oh-model-audit` keeps
snapshots for and `model-probe` checks availability for: without them a change on the provider's side
looks like "something got slow".

Done:

    code       ling-3.0-flash:free -> gemini-3.6-flash        code 61.9 against 42.2, our benchmark 4/4
               + ling-paid as the first fallback              the same model, now paid, pennies
    reasoning  nemotron-3-ultra -> minimax-m3                 agentic 63.3 against 27.3
               nemotron-ultra-nim as the first fallback       reasoning 79.8 has not gone anywhere
    bulk       gemma-4-31b-it -> gemini-3.5-flash-lite        our benchmark 4/4 against 1/4, gemma's code 18.5
    glm        timeout 240 -> 30                              it does not answer at all

I did not touch `plan` (nemotron-3-ultra, reasoning 79.8 — the selection chose the same) or `fast`
(flash-lite 60.0 against minimax's 59.0 — a tie). `review` stayed on deepseek-v4-pro: by index its code is
43.3 against gpt-oss-120b's 58, but our benchmark gave deepseek 4/4 while gpt-oss managed only 2/2 (NIM's
limit cut two tasks off). Benchmark it fully first, then change it.

Two mistakes of mine in the changes themselves, found by checking after the restart:

1. I moved `code` to Gemini but left `api_key: os.environ/OPENROUTER_API_KEY` — another provider's key.
   The primary was failing and the `ling-paid` fallback answered (2.3 s). That is why I check after every
   change **which model actually answered**, not whether an answer arrived.
2. I put minimax-m3 into `reasoning` and `bulk` at once, while NIM allows 40 requests/min for everything
   together — two high-frequency tiers on one minute's budget produce 429s. `bulk` went to Google, whose
   quota overlaps with nothing.

After the changes each tier answers with its own primary: code 1.3 s, bulk 0.6 s, reasoning 1.8 s, plan
1.0 s, fast 0.4 s, review 1.7 s.

### Real tier usage (measured from LiteLLM's logs, 7 days)

    tier        calls  peak/day  avg time  what answered
    plan         1525       771    10.3 s  nemotron-3-ultra @nim
    reasoning     731       398     8.4 s  nemotron-3-ultra @nim
    code          550       507     5.6 s  ling-3.0-flash:free (until 6 August)
    omni          168       158     7.3 s  a code fallback
    review        113        62    13.7 s  deepseek-v4-pro
    bulk           28        20     2.2 s  gemma-4-31b-it
    fast           24        13     0.5 s  flash-lite
    glm             7         3   265.5 s  ← 31 minutes of pure waiting for 7 calls

This inverts the priorities. I had been tuning `bulk` and `fast`, which together make 52 calls a week,
while `plan` makes 1,525 and eats the most time: 1,525 × 10.3 s ≈ 4.4 hours of waiting. The most valuable
change of the week turned out to be not a model swap but `timeout` for `glm` from 240 to 30.

`model-usage` now computes this from the `LiteLLM_SpendLogs` table (the model, the tier and the time of
every call) and writes the daily peak into `/etc/litellm/usage.json`.

### The order of criteria is fixed: the benchmark comes last

It used to be: our benchmark entered the weighted sum on a par with the external rating. That is wrong —
four small tasks cannot order models the index already distinguishes.

Now, and this matches how a person reasons:

1. **filter by the rating category** the tier requires (reasoning / code / agentic);
2. **rank** by rating + capacity + price + measured speed;
3. **the short list** is verified with a real call (availability and time);
4. **the benchmark at the end** — a veto for those that failed most of the checkable tasks, and a
   tie-breaker when scores differ by less than 0.03.

### Capacity thresholds from the real peak

They used to be guesses by role (200 for a thinking tier, 1,000 for `code`). Now they are the measured
peak plus half:

    plan        from 1156/day (peak 771)
    code        from  760/day (peak 507)
    reasoning   from  597/day (peak 398)
    review      from   93/day (peak 62)
    bulk        from   30/day (peak 20)

And that immediately produced a conclusion the guesses did not: **Google, with ~500 requests a day, holds
neither `plan` nor `code`**. So my own change of `code` → `gemini-3.6-flash` fails its own threshold; what
saves it is that the first fallback is `ling-paid` (the same model that served 507 calls a day at an
average of 5.6 s, now paid at $0.021/$0.063 per 1M — about $0.2 a day at our volume).

The decision here belongs to a person: either keep the free Gemini as primary with paid ling as the safety
net (as now), or make ling primary and pay ~$6 a month for the stability of the tier that runs most often
after `plan`.

### A rule instead of an edit: slow ≠ dead

GLM showed that my probe drew a false conclusion. The logs: 7 calls, **all 7 successful**, 149–451 s, on
average 265 s for a 44-token answer. So the model works — it is simply slower than anything else, and my
30 s timeout did not wait for it and declared it dead.

Fixed not in the config but in the tools, so that it holds on any rig:

- `model-probe` distinguishes a **failure** (HTTP, an empty answer) from **slowness** (a timeout). The
  latter no longer drops a model from consideration; it marks it.
- `model-plan` builds a chain like this: first everything faster than the local model, then the local one,
  then the slow ones. The local model is the natural yardstick: it never runs into limits and is measured
  at 42.8 s, so a model that needs minutes makes no sense ahead of it. The report says "to the tail, after
  the local one" with the reason.

In the config GLM moved to the end of all four chains (positions 18, 18, 11, 9) and got `timeout: 300`
back — in last place there is nothing to protect, and its scores (agentic 81, overall 70) are worth the
wait when everything else has already refused.

### An empty category is not "no data"

BenchLM leaves a category empty when there are too few benchmarks to average, but the raw results are in
the record. Because of this `gemma-4-26b` looked acceptable for `reasoning` (agentic empty), although its
raw numbers — `aaAgenticIndex 10.97`, `tau2Bench 43.6` — say the opposite.

`quality-index-build` now fills empty categories from the raw benchmarks: for each candidate benchmark a
least-squares line is fitted over the models that have both the benchmark and a published category, and a
model takes the first benchmark it actually has. A single predictor "by the widest coverage" does not
work: for agentic the best coverage belonged to `terminalBench2`, while the models without a category have
`aaAgenticIndex` and `tau2Bench`.

    agentic    imputed for 84 models
    coding     78
    knowledge  77
    reasoning  111

The result for the disputed models (imputed values are marked in the index with an `imputed` field):

    gemma-4-26b      agentic 21.9 (imputed)  ← it was empty, and that is exactly why it won `reasoning`
    minimax-m3       agentic 63.3 (published), reasoning 81.7 (imputed)
    nemotron-3-ultra agentic 27.3, reasoning 79.8 — both published
    ling-3.0-flash   agentic 54.0, code 42.2

Something useful from the raw data that the aggregates do not show: `mistral-medium-3.5` has **SWE-bench
Verified 77.6** and `tau2Bench 94.2` — so on real code and tool tasks it is stronger than its overall score
of 59 suggests.

A known inconsistency still to be fixed: the report sometimes shows a fallback with a higher score than
the primary (`reasoning`: 0.74 against 0.67). The cause is that scores are recomputed after the short list
is measured, while the provider order for round-robin is taken before that. The fix is to re-sort after
the measurements.

### Where the algorithm met the human conclusion, and one command for everything

Three rules closed the gap between what I recommended and what the script chose — all derived from data,
with no hints:

1. **Imputed values weigh less.** `minimax-m3` was winning `plan` on a reasoning score of 81.7 that is
   **imputed** by regression, against nemotron's published 79.8. Imputed values now count with a factor of
   0.85 and are marked with `~`. After that `plan` converged: nemotron-3-ultra.
2. **A provider has a budget the tiers share.** Tiers are assigned in descending order of load, and each
   reserves its peak at the provider, so the next one sees the remainder. In the report: "reserved at nim:
   771 requests/day".
3. **The primary is the best of those chosen.** The provider order was fixed before the measurements,
   which is how a fallback could end up scoring higher than the primary. The chain is now re-sorted after
   the measurements.

**And my own argument did not survive checking.** I insisted on splitting `plan` and `reasoning` across
different providers because of NIM's 40 requests/min. Measured: NVIDIA's weekly peak is **16 requests per
minute** — so the tiers do not peak simultaneously. The 429s I had seen were produced by my own parallel
measurements, not by the work. The algorithm was right and I was not.

`model-refresh` runs the whole chain in one command: usage → reliability → the quality index → the
catalogue → the plan with verification (and optionally with a benchmark of the short list). It installs
nothing: only `model-plan --apply --write` touches the live config.

### The final state of the routing

    plan       nemotron-3-ultra @nim     reasoning 79.8 published, 1514 successful calls
    code       minimax-m3 @nim           holds the 507/day peak; gemini-3.6-flash as a fallback on code 61.9
    review     gemini-3.6-flash          code 62 against deepseek's 43, free, our benchmark 4/4
    reasoning  minimax-m3 @nim           agentic 63.3 against nemotron's 27.3
    fast       gemini-3.5-flash-lite     0.4 s, 4/4
    bulk       gemini-3.5-flash-lite     20 calls/day, its quota separate from NIM's
    glm        at the end of every chain answers in 150–450 s — after the local model

### EvalPlus as a second source, and a wider code benchmark

**EvalPlus is connected** — `evalplus.github.io/results.json`, 120 models with `humaneval / humaneval+ /
mbpp / mbpp+`. The raw value is stored in the index under `evalplus`. But converting it onto the main
rating's scale is **deliberately not done**: only 7 models are shared, and the fit gave
`coding = 0.96*x − 43.48` — a line through noise. Below ten shared models the raw score stays and does not
overwrite the code category. This is the case where the right answer is "not enough data", not "here is a
number".

Another limit worth remembering: EvalPlus has `Codestral-22B-v0.1` (May 2024) while we run
`codestral-2508`. The coverage is worst exactly where it is needed most — on fresh coding models.

**The code part of the benchmark was widened** from one task to four, all checked by running them in node:

    code   a function with edge cases
    algo   merging intervals — an almost-right answer does not pass
    fim    fill in the missing middle of an existing function
    patch  given a buggy function and a failing case, return the whole fixed version

Together with `bug`, `json` and `logic` that is seven tasks. The results:

    codestral-2508          7/7 in 3.4 s
    gemini-3.5-flash-lite   7/7 in 4.3 s
    gemma-4-31b-it          1/7 in 97.9 s

So it still has not learned to tell the strong apart — both leaders scored full marks. But it catches the
weak more reliably: gemma is now 1/7 instead of 1/4, and it is visible that what it fails is precisely
code and format.

For discrimination at the top the tasks would have to be substantially harder: multi-file changes, long
context, subtle bugs. That is the next step, if it is ever needed.

Two faults found during this work, both mine: EvalPlus names were not stripped of parentheses ("DeepSeek-V3
(Nov 2024)"), which is why the shared-model count was zero at first; and empty `node` output after the
code crashed read as "nothing to check with" instead of "failed" — so broken answers were getting off
lightly.

### The budget belongs on the service, not on the key

A conversation stopped with `Budget has been exceeded! Current cost: 0.540439244, Max budget: 0.5`. That
was not a model's limit but the **bridge key's daily ceiling**. The consequence is worse than it looks:
LiteLLM rejects the request **before the model is chosen**, so the fallback chain does not run at all —
and the free models, which cost nothing, stop working too.

Who spent it: `deepseek/deepseek-v4-pro`, 57 calls through `deepseek-pro-or` — the paid fallback I had
added a few hours earlier when moving `review` to a free model. Under a "paid is off" policy, a paid model
second in a chain is not a safeguard but a delay.

Fixed constructively:

1. **The ceilings moved onto the paid models themselves**: `ling-paid` and `deepseek-pro-or` got $0.10/day
   each; `plan-paid` (0.3), `review-paid` (0.15) and three `reasoning-paid*` (0.01–0.02) already had them.
   Exceeding one now makes **a single model** unavailable, which is exactly the condition fallbacks exist
   for.
2. **The global ceilings were removed from the keys** (`studio-bridge`, `openhands-gui`,
   `openhands-profiles`, `premium-tier`). A key should not decide for every service at once.
3. **Paid models moved behind the local one** in every chain: `ling-paid` in `code`, `plan-paid` in
   `plan`, `deepseek-pro-or` and `plan-paid` in `review`, `review-paid` in `deep-review`.

The worst case for spend is now the sum of the individual models' ceilings, about $0.70 a day, and only if
everything free fails together with the local model.

The check after the change: all six tiers answer, and `review` went to the free fallback
`nemotron-3-super:free` (Gemini hit its per-minute quota) — so the chain works and leads to free, not to
paid.

### `/tier` shows the roles, not all 56 entries

For Canvas the bridge treats every LiteLLM alias as a profile, and links of chains were ending up in the
list (`omni`, `super-or`, `flash-25`, `gemma26`). `/tier` now shows nine roles plus a line "47 more
intermediate models from the chains — /tier all". Pinning a specific link by name is still possible.

### The Canvas critic had its own bill — and paid it from somebody else's

Investigating the budget stop led to a cause that was invisible from every side. In the Canvas settings:

    critic_enabled: true
    critic_model_name: "litellm_proxy/review"     <- a strong tier, and until yesterday a paid one too
    critic_mode: "finish_and_message"
    enable_iterative_refinement: true, max_refinement_iterations: 3

So on every finish and every message from the agent, Canvas calls the critic separately, up to three
passes. The user's conversation ran on `plan` the whole time (1,140 calls, $0) while the money was burnt by
the critic through `review`: 55 calls at 19:00 and another 57 at 00:20, each its own session. Hence the
feeling of "I switched to code and hit a limit" — the user's tier and the critic's tier are different
things.

Done: the critic got its own alias `critic` → `gemini-3.5-flash-lite` (499 ms, 7/7 in our benchmark,
Google's quota rather than NVIDIA's), with a chain of **free models only** (`fast`, `gemma26`, `minimax`,
the local one). The critic judges the completeness and format of an answer — that is discipline, not
depth, and it should never be the thing that spends money. The strong and limited models stayed in
`review`, where they come in once on finished work rather than at every step.

### A warning about a ceiling

Every ten minutes the bridge compares each paid model's daily spend with its ceiling (`/model/info` gives
the ceiling, `/spend/logs` the spend) and writes into the chat once per model per day:

    💸 `deepseek-pro-or` (deepseek/deepseek-v4-pro) has spent 80% of its daily ceiling: $0.080 of $0.10.
       When the ceiling is reached this model drops out of the chain — the rest keep working.

The wording is deliberate: after the ceilings moved onto the models, exhausting one no longer stops the
work, it only removes one link. Seven paid models are watched at the moment, with a combined ceiling of
$0.70 a day.

### A daily check that a model has not disappeared

In two days the providers removed three models — `ling-3.0-flash:free` moved to paid, `deepseek-v4-flash`
started returning 410, and `kimi-k2.6` a 404. Nothing ever "broke": LiteLLM quietly went to the next link,
and the only symptom was that the work got slower. This is precisely the class of failure that scripted
monitoring should catch, not a person going by feel.

`model-watch` (on devtools, where the bot is) makes seven trivial calls once a day at 09:20 — one per role,
`critic` included — and asks the proxy **which model answered**. It compares that with the one recorded as
primary. Then:

- the primary answered — silence, no message;
- a fallback answered — that is "the model disappeared or is not answering", reported to Telegram with
  both names;
- the alias failed entirely — the same, with the error text;
- along the way it shows the paid models' spend against their ceilings and mentions any past 80%.

Deliberately **through the proxy rather than per provider**: only the LiteLLM key is needed, exactly the
path the agent takes is checked, and a vanished primary reveals itself — because a different model
answers. Repeat messages about the same problem are not sent (the state is in
`/var/lib/model-watch/state.json`), so what arrives each day is only what changed.

The first run: all seven tiers answered with their primaries (0.4–2.4 s), the paid ceilings at zero.

Running it by hand: `model-watch` (silent when all is well), `model-watch --always` (always write),
`model-watch --quiet` (console output only).

### A full walk of the chains, not just the primary models

The daily check calls seven roles, i.e. it sees only the head of each chain. A fallback that has fallen off
stays invisible until it is needed — and it is needed exactly when something has already gone wrong.

We worked out whether checking everything is expensive: 57 aliases, one trivial call each, under a thousand
tokens in total. In tokens that is nothing; the constraint is the **number of requests**: OpenRouter free
gives 50 a day across all free models together, and eighteen of our aliases are there. So the full walk
runs once every three days, with a 1.6 s pause between calls (NVIDIA allows 40 a minute for everything)
and a 30 s timeout.

The very first walk paid for itself:

    ds-flash      FAILED APIError       deepseek-v4-flash — the same 410, still in the chains
    ling          FAILED NotFoundError  ling-3.0-flash:free — went paid, still in the chains
    transcribe    FAILED BadRequest     a false positive: this is Whisper, a chat request to it is invalid
    glm           slow                  answers in minutes, not dead
    nemo-mistral  slow
    super-or      slow

The dead links were removed from five chains (`ds-flash` from `code`, `reasoning`, `plan`, `review`; `ling`
from `cheap`, `reasoning`). The entries in `model_list` stayed — they cost nothing and preserve the
history, but routing no longer leads to them.

Non-chat aliases (`transcribe`, `image`, `image-pro`, `whisper`, `embed`) are excluded from the walk: a
chat request to them is invalid by construction, and reporting it would teach people to ignore the report.

Slow is kept separate from dead: a timeout means "we did not wait long enough", not "it is gone". GLM
answers in 150–450 s and sits at the tail of the chains for exactly that reason.

### The error "POST /conversations/None/events -> 422"

A message in a topic with no bound conversation (most often General) tried to go to `None` and showed a
422 about UUID format. The bridge now checks the binding first and says what to do: `/new`, `/sync` or
`/use <id>`. Plus `send_message` refuses to work without an identifier — so that no other call can
reproduce the same riddle.

### Context condensing: the thresholds were lowered

The `condenser` in Canvas *is* context condensing (`llm_summarizing`): when the history outgrows a
threshold, the older part is replaced with a summary from the model, recent events stay as they are, and
the first `keep_first` are never touched.

    was    max_size 200 events   max_tokens 100000   keep_first 24
    now    max_size 140          max_tokens  60000   keep_first 24

The token threshold matters more than the event one here: a conversation was sending ~64k input tokens per
step while condensing only began at 100k — so nearly every request went close to the size at which NVIDIA
cuts the stream. That is exactly what the second truncation looked like: `content` literally equal to
`reasoning_content`, the text ending mid-word, ~50 tokens, and no tool call after it.

The price: more frequent summaries, each one an extra model call (measured at ~10k input and 1.4k output —
trivial against a 64k step). The risk: details from the middle of a long session enter a summary sooner.
`keep_first: 24` was left alone — the task itself is there, and losing it in a summary means the agent
forgets what the work was about.

**This only affects new conversations.** An agent's configuration is frozen at creation: the current
conversation still has 200/100k, and a critic on `review` instead of the new `critic`. It is the same
property that makes the skills snapshot need a separate refresh step.

### Stalls: two classes, both now caught

1. **Announced an action and stopped** — the model writes "Let me add all the remaining Pennant classes" as
   an ordinary message instead of a tool call, and the SDK rightly treats that as the end of the turn.
2. **A truncated answer** — the provider closed the stream mid-word, so there was neither an answer nor a
   call.

The bridge recognises both by the shape of the last message (a promise of action, or missing closing
punctuation) and asks it to continue, with different text for each case. The counter is its own, not "once
per model": a stall is an event, not a piece of advice, so the nudge repeats if new events have appeared
since the last one — but no more than three times per conversation. The check is deliberately **outside**
the `if fresh:` block — it is needed precisely when there are no events.
