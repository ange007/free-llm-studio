# Setting this rig up on your own machines

What it is: an OpenHands Canvas agent driven from Telegram, running on free models through LiteLLM. The
bridge (`studio-bridge`) turns group topics into agent conversations, shows progress as a single card,
asks questions with buttons, switches the model tier by itself and nudges the agent when it starts
going in circles.

Read it in order. Steps 1–3 are yours; step 4 is a script.
Ukrainian copy: [SETUP-NEW-RIG.uk.md](SETUP-NEW-RIG.uk.md) — when they disagree, this file wins.

This is a runbook for **any** rig. It names machines by role and takes every address, container id and
name from one install config, `/etc/rig.conf` (section 3). What one particular rig measured, and what went
wrong on it, is kept apart in [docs/instance/our-rig-notes.md](docs/instance/our-rig-notes.md); the
sections below link to it where the "why" helps.

---

## Words used here

Defined once, because half the sentences below use them.

| Word | Means |
|---|---|
| **rig** | one installation of all this: the machines, stacks and configuration that make up a working setup |
| **canvas** | the agent server (OpenHands Canvas). It holds conversations, runs the model loop and owns the sandboxes |
| **bridge** | `studio-bridge`: the process between the Telegram group and the canvas. Turns topics into conversations, draws the progress card, switches tiers, restates goals |
| **conversation** | one unit of the agent's work, with its own history, tool set, model tier and sandbox. Frozen at creation: the tools and the model cannot change later |
| **sandbox** | the container a conversation edits files and runs commands in |
| **tier** | a role for a model — `plan`, `code`, `review`, `reasoning`, `fast`, `bulk`. Code asks for a tier, never for a model |
| **alias** | a name in LiteLLM that resolves to one deployment plus its fallback chain. Tiers are aliases; so are `gemini`, `vision` and the `*-fb1` links |
| **fallback chain** | the ordered alternatives behind an alias. Two links in a row never share a provider — that is the point of a fallback |
| **purse** | the shared budget of the paid subscription: three windows (5 hours, week, month). Not a per-model limit |
| **mirror** | `devtools-stacks/`: a daily copy of everything a rig is, and the thing a restore reads from |
| **kit** | this directory — documentation, keys and the mirror. `KIT_DIR` in `/etc/rig.conf` |
| **worktree** | a separate checkout for one task, so several agents can work without fighting over one tree |
| **ServerKit / `sk-run`** | the only way the agent reaches the application host. A whitelist of verbs behind a forced-command ssh key, not a shell |
| **goal** | a task handed to a conversation with a step budget. A plain message buys one turn; a goal keeps it working (measured: 15 actions against 54) |
| **role** | what a machine does for the rig: **gateway host**, **devtools host**, **app host**, **local-model host**, **hypervisor** (section 2). One machine may play several |

## 1. What to register

| Service | Why | Where | Required |
|---|---|---|---|
| Telegram bot | drive it from your phone | [@BotFather](https://t.me/BotFather) → `/newbot` → token | yes |
| Group with topics | one topic = one agent conversation | create a supergroup → Settings → Topics → on | yes |
| LLM providers | the models themselves | see `docs/models/providers.md` here: the free ones and their limits | yes |
| LiteLLM | one key and model aliases (`plan`, `code`, `review`) instead of a dozen APIs | self-hosted, docker | yes |
| MEGA (or any S3/rsync) | the configuration mirror a rig is restored from | mega.nz, 20 GB free | no, but strongly advised |
| Context7 | library documentation as MCP | mcp.context7.com, no registration | no |
| ntfy | push when a long task finishes | your own container or ntfy.sh | no |

The bot must **not** be a group admin, but it does need to read messages: disable Privacy Mode in
BotFather (`/setprivacy` → Disable), otherwise it never sees commands in topics.

## 2. Hardware and roles

A rig is made of up to five roles. Everything below names a machine by its role; section 3 says how a
role becomes an address and a container id on your rig.

| Role | What runs there | Needed |
|---|---|---|
| **devtools host** | `agent-canvas`, `studio-bridge`, the panel (`review-server`), the small MCP servers; the agent's sandboxes | yes |
| **gateway host** | LiteLLM, its Postgres, the `model-*` tools and their timers | yes (it may share a machine with the devtools host on a small rig, but then a gateway restart takes the agents with it) |
| **app host** | the applications the agent works on, reached only through ServerKit | optional |
| **local-model host** | Ollama and `install-local-model.sh`'s guard | optional |
| **hypervisor** | the machine that runs the guests above as containers/VMs: `rig-update`, `rig-inventory`, the backup job | optional; without one, these roles are plain machines |

Minimum: one machine with Docker — 4 vCPU, 8 GB RAM, 40 GB disk. It runs `agent-canvas`, `studio-bridge`
and the small MCP servers; the agent's sandboxes live there too.

If code is actually executed (tests, migrations, dev servers), a second machine for the applications is
better, and then you need `serverkit-mcp` with an ssh key to it. Use a **forced command** on that key:
the agent gets a whitelist of actions (`sk-run`), not a shell. Without that, the agent has root on the
application host.

Projects are mounted into `agent-canvas` as `/workspace/<project>`. The layout is free: `libs/`,
`components/`, `packages/`, `apps/` are expanded one level deeper automatically.

A local model, if you want one at the end of the chains, gets **its own machine or container**, not the
gateway's. `install-local-model.sh` sets it up with a guard that refuses a load the host cannot afford.
[docs/LOCAL-MODEL.md](docs/LOCAL-MODEL.md) explains why: on an integrated GPU the model's memory is invisible to
container limits. It also covers what small hardware delivers. The gateway reaches the local model through
its usual `localhost:11434`, forwarded to the local-model host by an `ollama-remote.socket` unit, so no
chain needs to know the model moved. If Ollama and open-webui used to live in the gateway's container, remove
them there once the move works; keep an archive of open-webui's data and the old units first. How this went
on one rig: [our-rig-notes](docs/instance/our-rig-notes.md#section-2-of-the-setup-doc-the-local-model).

## 3. Configuration to fill in

**`/etc/rig.conf`** is the install config: the handful of things that differ between one rig and another,
and the only place a role gets its address or its guest id. Readable from bash (`. /etc/rig.conf`) and
from python (`import rigconf`); an environment variable of the same name wins, and without the file the
scripts fall back to the values they were written with. Start from
[`devtools-stacks/host-scripts/rig.conf.example`](devtools-stacks/host-scripts/rig.conf.example), which
documents every key; `bootstrap.sh` (section 4) creates and extends the file on the devtools host. The
mirror carries the **template** only — the live file holds one installation's addresses, keys and time
zone, and `stacks-backup` refuses it by name.

### What reads it, and what has to be beside it

`import rigconf` needs two more files than the parser itself, because they are the parser's own imports:
the Core's `lib/envfile.py` and `lib/filestore.py`. On a host that installs the rig for the first time
none of the three are in place yet, so the order is: **`bootstrap.sh` lays the whole chain, then
`oh-provision` reads the config through it.** That is why a public kit also carries a checkout of the
Core beside the mirror — `core.pin` in this repository names the commit — and why `oh-provision` refuses
with one sentence instead of guessing when the chain is not there.

```bash
git clone <core> core                 # beside devtools-stacks/, at the commit core.pin names
git -C core checkout $(cut -d' ' -f2 core.pin)
ls core/lib/envfile.py core/lib/filestore.py    # both must be there
```

| key | meaning |
|---|---|
| `PROJECTS_ROOT` | the directory the projects live in (an ordinary directory, or a mount from the app host) |
| `KIT_DIR` | the directory holding this kit's documentation and keys, inside the projects root |
| `WORKSPACE_ROOT` | the directory `agent-canvas` mounts as `/workspace`; normally the projects root |
| `APP_HOST_PROJECTS_ROOT` | the path the projects have on the app host, when that is not this machine |
| `LITELLM_URL` | **gateway host**: where LiteLLM answers, routable from inside a container |
| `RIG_API_PORT` | the gateway's narrow control endpoint (port only; the host comes from `LITELLM_URL`) |
| `CANVAS_UI_URL`, `CODE_URL`, `GATEWAY_UI_URL` | **devtools host**: the panel top bar's links out (canvas UI, code-server, LiteLLM UI), each drawn only when set; the canvas one also needs the rooms half on. Nothing is guessed: unset means no link |
| `SK_MCP_URL`, `WEBSEARCH_MCP_URL` | **devtools host**: the MCP endpoints the canvas dials, by routable address |
| `APPHOST` | **app host**: the machine the `serverkit-mcp` key is authorised on |
| `RIG_GATEWAY_CT`, `RIG_DEVTOOLS_CT`, `RIG_LOCAL_MODEL_CT`, `RIG_APPHOST_VM` | **hypervisor only**: the container or VM id behind each role. Every hypervisor script reads them (`rigguests.py`, installed beside them). Unset, `rig-update` finds the guest by hostname (`gateway`, `devtools`, `llm-local`, `docker`) |
| `DEFAULT_LANG`, `CANVAS_LANES` | the fallback answer language; the lanes that get a canvas LLM profile |

Used by `env-backup`, `shadow-snap`, `shadow-mirror`, `stacks-backup`, `shared-map-gen`,
`oh-hooks-apply`, `oh-skills-lint`, `oh-model-bench`, `oh-provision`. To check a new rig picked it up
without waiting for timers:

```bash
PROJECTS_ROOT=/path/to/projects env-backup      # must walk your projects, not the defaults
```

**On the hypervisor**, every command below that reaches a guest takes its id from this file. Load it
first, then use the variable, never a typed number:

```bash
. /etc/rig.conf
pct exec "$RIG_GATEWAY_CT" -- systemctl is-active litellm
```

```bash
cp /opt/stacks/studio-bridge/.env.example /opt/stacks/studio-bridge/.env
$EDITOR /opt/stacks/studio-bridge/.env
```

Four are mandatory: `TG_BOT_TOKEN`, `TG_ALLOWED_CHATS`, `CANVAS_SESSION_KEY`, `LITELLM_URL`
(+`LITELLM_KEY`). An empty `TG_ALLOWED_CHATS` lets nobody in — get your id with `/id` to the bot or
from `docker logs studio-bridge`. Every other knob is described in `.env.example` itself.

Secrets live **only** in `.env`. They are deliberately absent from `compose.yaml`, because that file
goes into the mirror.

## 4. Deploy

On a **fresh** machine `oh-provision` does not exist yet — it lives in the mirror. So first:

```bash
./bootstrap.sh          # dry run: prerequisites, host scripts, /etc/rig.conf
./bootstrap.sh --apply  # install the scripts into /usr/local/bin, then show oh-provision's dry run
```

`bootstrap.sh` **will not overwrite** a host script that is newer than the mirror's copy: that is an
edit `stacks-backup` has not collected yet, and overwriting it would lose work. Those are skipped and
named (`--force` if you really do mean to reset the host to the mirror).

It puts three kinds of thing in place, in this order: the host scripts (their Python modules into
`/usr/local/lib`), the config reader's chain — the mirror's `rigconf.py` plus the Core's `envfile.py`
and `filestore.py`, so `oh-provision` can read `/etc/rig.conf` at all — and then the config file
itself. Only after that does it run `oh-provision`'s dry run.

Then the deployment itself:

```bash
oh-provision            # dry run: prints what it would do, changes nothing
oh-provision --apply    # do it
```

Order inside: stacks from the mirror → host scripts → `/etc/openhands` → skills, sub-agents, hooks →
systemd → `docker compose up -d --build` (`agent-canvas` first, because it serves the API the bridge
needs) → `oh-apply-config` → `oh-verify-infra`.

If `oh-provision` says it has no parser chain to read the config with, the Core beside the mirror is
missing or at the wrong commit — nothing was changed; fix that first (section 3).

### Installing somewhere other than `/usr/local`

A rebuild drill, a test of a clean install and a container image all lay the rig into a root of their
own. Three settings name that root, and nothing else about the run changes:

| setting | default | what it names |
|---|---|---|
| `RIG_BIN` | `/usr/local/bin` | the executable host scripts |
| `RIG_LIB` | `/usr/local/lib` | the Python host scripts and the parser chain |
| `RIG_CONF` | `/etc/rig.conf` | the install config (`rigconf.py` reads the same name) |
| `FREE_LLM_LIB` | `$RIG_LIB/free-llm` | the Core's own library directory |

```bash
ROOT=/tmp/empty-root
RIG_CONF=$ROOT/etc/rig.conf RIG_LIB=$ROOT/usr/local/lib RIG_BIN=$ROOT/usr/local/bin \
  ./bootstrap.sh --apply --root /path/to/projects
RIG_CONF=$ROOT/etc/rig.conf RIG_LIB=$ROOT/usr/local/lib RIG_BIN=$ROOT/usr/local/bin \
  /usr/local/bin/oh-provision
```

They name what the scripts, the parser chain and the config install into and read from — enough to prove
a clean install from an empty system root with a dry run, which is where
`tests/test_bootstrap_lays_the_parser_before_the_config_is_read.py` does exactly that. They do **not**
move the rest of what a live host owns: an `--apply` still writes `/root/.openhands*`, `/etc/openhands`
and the two `/usr/local/share` trees, so install a rig into a root of your own with the dry run, and
onto the real host with `--apply`.

With no mirror (a first rig rather than a restore), copy `/opt/stacks/*` and `/root/.openhands*/skills`
from a working rig by hand, then `oh-apply-config` as usual.

The gateway host is installed separately, with `install.sh` from this repository (`bash install.sh`, or
`--unattended` with the provider key in the environment); it asks for one provider key and prints the
address to put in `LITELLM_URL`.

## 4a-2. Upgrading LiteLLM, the canvas, the local model and the OS — `rig-update`, one command each

On the hypervisor, as root:

```bash
rig-update status                 # read-only: installed vs latest, how old, security updates, are rooms idle
rig-update litellm --dry-run      # the plan, the ledger check, and whether a real run would refuse
rig-update litellm [<version>] --post-install /usr/local/lib/rig-update/litellm-local-fixes   # then for real
rig-update canvas  [latest|sha256:…]   rig-update image <stack> [tag]   # digest-pinned compose images
rig-update ollama  [<version>]    rig-update os <gateway|devtools|local-model|apphost|id>
```

(`--post-install` is only needed where the gateway carries local patches, see below; without any,
`rig-update litellm [<version>]` is the whole command.)

Every update does the same five things in the same order: **backup → wait for idle → update → verify →
automatic rollback + rig-notify on failure**. "Idle" means no canvas room is `running` (bounded by
`--wait`, 30 min by default; a canvas that cannot be asked counts as busy), then at most one drain for
the gateway's in-flight requests. `--dry-run` works for all of them and changes nothing. Nothing runs
unattended: `rig-update-status.timer` only runs `status --notify`, which tells a person about pending
security updates and releases that have been out for 14 days, once a week per finding.

What each one backs up, and how it proves the result:

| | backup | verify |
|---|---|---|
| `litellm` | `pg_dump -Fc`, `config.yaml`, `.env`, `providers.yaml`, the tool environment (`cp -al`) in `/var/backups/rig-update/` on the gateway | readiness + database, a virtual key written and deleted through Prisma, a real completion on `lane`, `llm-verify` (only an alias that answered before and fails now counts) |
| `canvas` / `image` | the compose file, and for the canvas `/root/.openhands-canvas` minus `bash_events` and `cache`; the old image stays local | containers running on the new digest; for the canvas `/api/conversations/count`, `/api/settings`, and a conversation created, read back and deleted |
| `ollama` | binary, `/usr/local/lib/ollama` (hard links), the unit and its drop-ins | `/api/version`, ollama-floor answers, a real answer from the watchdog's model through the floor |
| `os` | `pct snapshot` / `qm snapshot`, deleted after success; a guest with a bind mount cannot be snapshotted by name, so a `vzdump` of the storage named by `RIG_UPDATE_DUMP_STORAGE` (default `local`) is taken instead | no unit newly failed, every container with a restart policy still runs, the role's own check |

What `rig-update litellm` does that the manual steps below never did:

* **The migration ledger.** If the gateway's Postgres has no `_prisma_migrations` table (the schema was
  pushed rather than migrated) and the unit's PATH has no `prisma` CLI, LiteLLM never migrates on boot
  ("DATABASE_URL found in environment, but prisma package not found"). Before anything else the tool builds
  a shadow database from the installed migrations, diffs it against the live schema with `prisma migrate
  diff`, and resolves as applied exactly the migrations whose result is proven identical. The rest stay
  pending, and the upgrade's own `prisma migrate deploy` applies them with the new ones. If no set
  reproduces the live schema, it refuses and saves the diff to `/var/backups/rig-update/ledger-diff-*.sql`.
* **Local patches.** Every file of the installed `litellm` is checked against its wheel's RECORD hash. If
  you carry local patches, `uv tool install --force` would drop them silently, so the tool refuses unless
  given `--post-install <script>` (put the fixes back after the install, before the restart; rc != 0 rolls
  back) or `--drop-local-patches`. A fix script should find each fix by exact anchors, refuse (rc 2) on
  anything it does not recognise, and be a no-op where the fix is already there. This repository ships one
  for the two patches its own gateway carries, `core/litellm/litellm-local-fixes`
  (installed on the hypervisor as `/usr/local/lib/rig-update/litellm-local-fixes` by `rig/.rig-update.py`;
  `litellm-local-fixes --check` inside the gateway says what it would do). A new rig with a stock LiteLLM
  has no patches and needs neither flag. Details:
  [our-rig-notes](docs/instance/our-rig-notes.md#section-4a-2-upgrades).
* **The restart.** It holds `litellm-reload`'s own lock for the whole update, so no guard restarts the
  proxy under it, and it waits for the new process rather than for any 200.

### The manual fallback

Only if `rig-update` itself cannot run. `uv tool install --force` rebuilds the venv from scratch and loses
whatever was installed alongside.
For LiteLLM that is **prisma**: the `litellm[proxy]` package does not pull it, the proxy will not start
without it, and after installing it the client still has to be generated against the schema. Doing this
piecemeal has taken a gateway down for minutes and killed working agents. With no ledger (`select
to_regclass('_prisma_migrations')` is NULL) do not run `migrate deploy` by hand: it fails with P3005, and
LiteLLM's own recovery marks every migration applied, including ones that never ran.

```bash
T=/root/.local/share/uv/tools/litellm
pg_dump "$(grep -oE 'DATABASE_URL=.*' /etc/litellm/.env | cut -d= -f2-)" > /root/litellm-before.sql
cp /etc/litellm/config.yaml /root/config.yaml.before
uv tool install "litellm[proxy]==<version>" --with prisma --with google-cloud-aiplatform --force
export PATH=$T/bin:$PATH        # the generator looks for prisma-client-py on PATH
$T/bin/python -m prisma generate --schema $T/lib/python3.12/site-packages/litellm_proxy_extras/schema.prisma
$T/bin/prisma migrate deploy --schema $T/lib/python3.12/site-packages/litellm_proxy_extras/schema.prisma  # only with a ledger
litellm-reload --force --why "litellm upgrade"   # drains, and defers while requests are in flight
llm-verify                      # must be zero FAIL
```

Two easy mistakes:

* **rolling back on an assumption.** A crash after an upgrade looks like version incompatibility and may
  be a lost dependency — in which case the rollback crashes identically. Read the traceback first:
  `ModuleNotFoundError: prisma` and `Unable to find Prisma binaries. Please run 'prisma generate' first.`
  name the cause outright;
* **doing it while agents are working.** For an agent, gateway downtime is not a pause but a
  disconnect: conversations go to `error` and need `POST /conversations/<id>/run`. The work on disk
  survives.

## 4a-3. Rebuilding the gateway from zero — a fresh container plus its saved state

Proved by a drill (record: `docs/research/2026-10-05-rebuild-drill-gateway.md`): a new Debian 13 container
became a gateway with the same model groups and the same `model-plan --check` output as the live one.
Order matters: the installer must not run before the saved `.env` is in place, and the saved `config.yaml`
must not be re-planned. Sizes and what the drill saw: [our-rig-notes](docs/instance/our-rig-notes.md#sections-4a-3-and-4a-4-the-rebuild-drills).

On the hypervisor, name the two containers once (the new one is whatever id you created):

```bash
. /etc/rig.conf
OLD_CT="$RIG_GATEWAY_CT"        # the gateway being replaced (or the state source, if it is still up)
NEW_CT=<id of the new container>
```

1. **Container.** Debian 13, 2 cores, 3 GB RAM, a 10 GB root disk is enough for the proxy and Postgres
   (a live gateway grows with caches), its own IP. Put the repo on it (`git clone` or a tarball).
2. **Restore `/etc/litellm` first** (state files, `.env`, `provider-request.key`, `room-keys.token`,
   `rig-api-token`; not `*.py`, `*.bak*`, `cache/`). From the hypervisor, streamed, never through a synced path:
   `pct exec "$OLD_CT" -- tar cf - -C /etc/litellm --exclude='*.bak*' --exclude='*.py' --exclude=cache --exclude=.git . |
   pct exec "$NEW_CT" -- tar xpf - -C /etc/litellm` (mode 0700 on the directory, `.env` 0600).
3. **Install, pinned to the version the state was written by**, and without the first-install steps:
   `LITELLM_VERSION=<version of the old gateway> bash install.sh --unattended --rebuild` (`litellm --version`
   on the old one, or `/root/.local/share/uv/tools/litellm/uv-receipt.toml`). It installs packages, LiteLLM +
   Prisma, the tools, **the callback modules into `/etc/litellm`**, the units and the proxy's two drop-ins, and
   creates Postgres role `litellm` with the password from the restored `DATABASE_URL`. It does not start the
   proxy, ask a provider, or touch `config.yaml`.
4. **Put back the local LiteLLM fixes**, if the old gateway carried any: `/usr/local/bin/litellm-local-fixes`
   (`--check` first; the same script `rig-update litellm --post-install` uses). Skipping it brings back the
   Prisma engine crash loop.
5. **Restore the rest of the state**: `/root/.config/litellm` and `/var/lib/litellm-signin` (the Copilot and
   ChatGPT sign-in tokens, 0700), `/var/lib/litellm`, `/var/lib/model-*`, `/var/lib/litellm-unpin`,
   `/var/lib/litellm-reload`, `/var/lib/provider-requests`.
6. **Load the database.** The dump is plain SQL with the schema (no spend-log rows). The role already exists,
   so: `su postgres -c 'dropdb litellm && createdb -O litellm litellm'`, then `psql litellm < dump.sql`
   as postgres. If the live database has no `_prisma_migrations` ledger, the dump has none either and
   LiteLLM baselines on first boot; do not run `migrate deploy` by hand (P3005).
7. **Start and check.** `systemctl enable --now litellm`; `/health/liveliness` is 200 in under a minute;
   `/v1/models` must list the old gateway's groups; `model-plan --check` must match the old one's output.
   Only then enable the timers the old gateway ran (`systemctl list-unit-files --state=enabled --type=timer`
   there): the installer installs their units but starts none on a rebuild. Point `LITELLM_URL` in every
   `/etc/rig.conf` at the new container if its address changed, and `RIG_GATEWAY_CT` at its id.

Not restored by any of this, and needed for a full copy of a gateway: the unit that forwards `localhost:11434`
to the local-model host, any timer units and `50-notify-on-failure.conf` drop-ins your rig added by patch
scripts rather than by the install, and `/etc/rig.conf`.

## 4a-4. Rebuilding the devtools host from zero — a fresh container plus its saved state

Proved by a drill (record: `docs/research/2026-10-05-rebuild-drill-devtools.md`): a new Debian 13 container
became a devtools host whose panel, canvas and bridge matched the live one. The order matters: state first,
then the installers, and `oh-provision` needs `--force` because the state directories already exist. Sizes
and what is not restored on our rig: [our-rig-notes](docs/instance/our-rig-notes.md#sections-4a-3-and-4a-4-the-rebuild-drills).

On the hypervisor, as above:

```bash
. /etc/rig.conf
OLD_CT="$RIG_DEVTOOLS_CT"
NEW_CT=<id of the new container>
```

1. **Container.** Debian 13, features `nesting=1,keyctl=1` (docker inside), 16 GB root disk and 6 GB RAM is
   enough for the canvas, the bridge and the proxy (a live host grows with images, room records and logs),
   the projects share as a bind mount `mp0: <host path of the projects share>,mp=<PROJECTS_ROOT>` (add
   `,ro=1` for anything that is not the real host), its own IP.
2. **Packages.** `apt-get install -y ca-certificates curl python3 python3-yaml python3-requests git openssl
   ripgrep sqlite3 universal-ctags openssh-client`, then Docker CE from Docker's own apt repository
   (`docker-ce docker-ce-cli containerd.io docker-compose-plugin`). Without `python3-yaml` the panel exits at
   its first import.
3. **The repo** on it, as a clone or a tarball, for example in `/root/repo`.
4. **Restore the declared state first**, streamed from the old container through the hypervisor
   (`pct exec "$OLD_CT" -- tar cpf - -C / <paths> | pct exec "$NEW_CT" -- tar xpf - -C /`), never through a
   synced path: `/etc/rig.conf`, `/etc/rig-notify.conf`; `/var/lib/{review-server,rig,rig-autodispatch,rig-notify,rig-overseer,
   rig-stale-holds,canvas-watch,model-watch,sk-worktree-rooms,stack-update}`; `/etc/ssl/review-panel`
   (`panel.key` 0600); `/root/keys.md`, `/root/.bridge-hook-token` (0600), `/opt/stacks/serverkit-mcp/id_sk`;
   the `.env` of `agent-canvas` and `studio-bridge` (the canvas `.env` holds the key `secrets.json` is encrypted
   with: restore the two together); `/opt/stacks/proxy/certs`; the bridge's `data/` (`state.json`,
   `held-notices.json`, `notices-bridge.jsonl`, `project-*.json`, `panel-settings.json`, `reviews/`, `tools/`,
   `keys/`); `/root/.openhands-canvas` without `agent-canvas/`, `skills`, `hooks` and `cache` (`settings.json`,
   `secrets.json`, `workspaces.json`, `agent-profiles`, `agents`, `profiles`, `memory`, `provider-connections`,
   `hooks-state`, `outbox`); the three live SQLite files (`automation/automations.db`, ntfy `user.db`, homarr
   `db.sqlite`) as a dump loaded into a new file (`sqlite3 new.db < dump`), never a copy of the live file.
5. **Install.** `bash bootstrap.sh --apply`, then
   `MIRROR=$PWD/devtools-stacks oh-provision --apply --force` (the mirror is the repo's `devtools-stacks`, or
   the copy of it in your kit directory; the bridge's `data/state.json` is kept). It builds the stacks,
   installs rigcore, the panel and the host scripts, and starts the panel and the canvas. It starts none of
   the timers `oh-provision` lists as owed (`rig-autodispatch`, `goal-watch`, and the rest): look at the
   settings first, then `oh-provision --apply --timers`.
6. **Check.** `curl :8099/api/now`, `/api/inbox`, `/api/projects` and `/settings` answer 200; the settings
   store (`/var/lib/rig/settings.json`) has the old values; `docker ps` shows `agent-canvas` healthy and
   `studio-bridge` with no `Traceback`; `rig-autodispatch --dry-run` prints the old pool line. Rooms are not part
   of the saved state: the bridge releases the topic bindings of rooms the new canvas does not have (it logs
   each one). Then set `RIG_DEVTOOLS_CT` to the new id.

A rebuild that is **not** the real host (a drill) must be made unable to speak first: `TELEGRAM_OFF=1` in
`/opt/stacks/studio-bridge/.env`, settings `platform` = `none` and `dispatch.mode` = `off` in the restored store,
the projects share read-only, and no route from the container to the gateway, the application host and the live
canvas.

Not restored by any of this, and needed for a full copy of a devtools host: the units and scripts your rig
added by patch scripts rather than by `oh-provision` (see `oh-provision`'s own dry run for what it owes),
`/etc/docker/daemon.json`, `/root/.ssh/authorized_keys`, and any stack that has no source in the repo (for
example `code-server`, `homarr`). Our list: [our-rig-notes](docs/instance/our-rig-notes.md#sections-4a-3-and-4a-4-the-rebuild-drills).

## 4a-5. Backing up what cannot be rebuilt — `rig-backup`

The nightly vzdump of every guest copies operating systems, images and caches (52 GB) and shares the pool it protects.
`rig-backup` keeps only state that changes and cannot be fetched again, with [restic](https://restic.net): one
encrypted repository per host, a repository host that accepts appends only, and an encrypted copy of the
repositories in a synced folder. Needs Python 3.11+ (`tomllib`) and `restic` on every host.

- **What is kept** is declared by each component in `/etc/rig-backup.d/<component>.toml`, installed with it
  (`devtools-stacks/rig-backup.d/`). Edit one, or add `user-<name>.toml` (an example, disabled:
  `user-kontrl.toml.example`) to keep your own application's data. Databases are dumped (Postgres) or copied through the
  backup API (SQLite), never copied as live files. Canvas conversations: only the live rooms, without `bash_events`.
- **Install**, one script per host, each idempotent and writing only with `--apply`: `rig/state-backup-hypervisor.py`
  first (restic, a checksum-pinned `rest-server`, the repository host), then `-gateway`, `-devtools`, `-apphost`, then
  `rig-backup enroll --host NAME --via "<how to reach it>"` on the repository host for each guest, then each guest's
  script again to enable its timer.
- **Your passphrase.** The install makes a random key per repository. You add your own passphrase as a second key
  yourself, once, at restic's own prompt (`rig-backup owner-key-command` prints the command). Never put it in a file,
  an argument or a variable: it is the only way back in if every host is lost.
- **MEGA.** The key files and staged dumps are refused on any synced path (a configured sync root, a parent directory
  with a sync marker, a network mount). Only the ciphertext repositories are copied to a synced folder.
- **Restore.** Reinstall the host as in 4a-3 and 4a-4, then `rig-backup restore <component> --in-place --yes`, in the order
  the manifests give (`after`). The gateway restores in this order: the recorded LiteLLM release (`versions.txt`), its
  local patches, the Postgres role, then the dump. The app host's git mirrors come from the backup, not from MEGA; run
  `mega-login` by hand (the MEGA session is not backed up).
- **Proof.** `rig-backup verify` runs monthly: it restores to a scratch directory, loads every dump into a scratch
  database and looks for state no manifest declares. A failure, or no check for 40 days, is a critical notice.

## 4b. Choosing model services

On the gateway host:

```bash
model-setup
```

The wizard (whiptail, checkboxes) asks exactly what a person has to decide:

1. **which services to use** — a list with their limits and whether a key is already present;
2. **the key**, if one is missing — entered once, appended to `/etc/litellm/.env`;
3. **whether paid is allowed** — a separate question, because it is money; the usual answer is no;
4. **which local models** may sit in fallbacks, and which one is the last link.

Everything else is derived: `model-catalog` asks the chosen services what they offer and enriches it
from `models.dev` and LiteLLM's price list (context, prices, request limits, **whether the model can
call tools** — without that the agent cannot work with it). `model-plan` builds the tiers from that:
smartest for `plan`, fastest for `fast`, highest-throughput for `bulk`, each fallback from a different
service, the last one local.

The wizard does not touch the live `config.yaml`: that holds `rpm`, `tpm` and timeouts no catalogue
knows about. `model-plan --apply` writes a proposal alongside and shows the diff; only
`--apply --write` installs it.

## 4c. How the rig picks models by itself

After `model-setup` there is a policy — which services are allowed. The rest is derived from
measurements, in one command:

```bash
model-refresh          # the whole pipeline, changes nothing
SCORE=0 model-refresh  # without running the check tasks — faster
```

| step | tool | where the data comes from |
|---|---|---|
| what we actually called | `model-usage` | LiteLLM's own log table: daily peak per tier, request size |
| whether the provider answers | `model-reliability` | the same table: success rate, average time |
| how smart the model is | `quality-index-build` | BenchLM (380 models, categories) + EvalPlus (code) |
| what exists at all | `model-catalog` | provider APIs + models.dev + LiteLLM's price list |
| whether the model is alive | `model-probe` | a real call with a short timeout |
| whether it can do the job | `model-score` | seven tasks checked by running them (needs `node`) |
| what the routing would be | `model-plan --verify` | all of the above, with a reason per choice |
| a second opinion | `model-advise` | the same table handed to a strong model, which then verifies its own advice by calling |

Only `model-plan --apply --write` touches the live config. Everything else reads and proposes.

**What a person decides, and what is derived.** The person sets policy: which services are allowed,
whether paid is permitted, what counts as "free in practice" (Mistral within its credit, say), which
local model ends the chain. The rest comes from data: capacity thresholds from the measured peak,
ordering from the rating in the category that tier needs, availability and speed from real calls,
suitability from the tasks.

**Data files** (all in `/etc/litellm/`, all rebuildable):

    providers.yaml        policy: services, weights, thresholds, the local floor
    quality-index.json    ratings per category; anything inferred is marked `imputed`
    model-catalog.json    what providers offer, with prices and limits
    probe.json            who answered, how fast, when
    bench.json            our seven tasks: score and time
    usage.json            peak calls per day per tier
    reliability.json      success rate per provider
    tokens.json           average request size per tier

**Worth knowing up front.** Providers remove models without notice. The config does not break, it quietly
slides onto a fallback, so `model-refresh` is worth running weekly and after every "something got slower".

### Supervision and money

- `model-watch` — a daily check (systemd timer): do the chosen models answer, and is a fallback
  already carrying the load. Writes to Telegram only when something changed. This is what catches a
  model disappearing from a provider's free tier.
- `model-prune` (timer on the gateway host) — removes an alias when the provider **says
  outright** the model is gone: 404, 410, `no such model`. Three separate days in a row, with a
  long-timeout retry before each strike. **A timeout never counts.** The strongest free models take
  minutes to warm up; a "did not answer, deleting" rule would cut exactly those. A dead model
  answers fast and unambiguously. It leaves the local model alone (the floor of every chain), a sole
  alias, and anything marked `keep:`. What is removed lands in `/etc/litellm/quarantine.yaml` with the
  reason; `model-prune --restore <alias>` brings it back, `--force <alias>` removes one on demand
  (after checking that it really is silent).
- Spend ceilings sit **on paid models**, not on the key. Exceeding one drops a single model out of a
  chain instead of stopping the work. The bridge warns at 80% of a ceiling.
- The Canvas critic (`verification.critic_model_name`) must point at a **cheap free** alias: it runs on
  every step, up to three passes.

### The commit at the end of a task

When a task's plan closes, `goal-watch` makes a **local** commit per project. Not tidiness for its own
sake: a run that opens `git status` and sees a hundred modified files it did not write cannot tell its
own work from the previous task's, and may decide the tree is somebody else's and close nothing. After
the commit, `git status` shows only current work and `git diff HEAD~1` shows what the last task did.

Two boundaries make it safe:

- **the bridge commits, not the agent.** The `deny-git-writes` guard stays in place: a model that can
  commit can also rewrite history. It is two layers, because one was not enough: review-server sends
  `hook_config` with every dispatch and will not dispatch without it (the canvas takes hooks only from the
  create body), `deny-git-writes.py` parses the command (operators, subshells, `-c` strings, env prefixes,
  wrappers) instead of matching a regex, and under it `git-guard.py` is the canvas gitconfig's
  `core.hooksPath`: its `reference-transaction` and `pre-push` hooks refuse any ref update or push from an
  agent's terminal (the terminal tool runs in the canvas's tmux server; `git_commit_task` runs through the
  agent-server's `/bash/execute_bash_command`, which is not). Every other hook name hands over to the
  repository's own `.git/hooks`. Repositories outside the project roots, such as a test suite's scratch
  repo in `/tmp`, are not guarded;
- **nothing is pushed.** The commit is strictly local — the word `push` does not appear in this path at
  all. Before committing, the staged diff is scanned for live key shapes (`sk-`, `sk_live_`, `AIza`,
  `ghp_`, private keys); if anything matches, the commit is cancelled rather than "fixed".

**The commit comes before the question "does the branch carry anything".** Since the agent cannot commit,
an ending that asked the branch first would stop every room that did real work at "the branch carries
nothing". So when a room finishes, uses up its redrives, stops fatally or has its conversation deleted,
the bridge commits whatever is uncommitted in the room's **own** tree (junk such as `*.timestamp-*.mjs` is
neither counted nor committed), and the usual ending follows: its own run, an independent reviewer, the
owner's card. Panel-dispatched rooms, which write no goal record, are adopted from their tags.

**The terminal's own root is narrowed the same way.** The canvas image's uid 10001 (`openhands`, the room's
own terminal) ships with `NOPASSWD: ALL` sudo, a line baked into the image's `/etc/sudoers` that sits after
`@includedir /etc/sudoers.d` and so out-ranks anything dropped there. `agent-canvas/compose.yaml` therefore
bind-mounts `/root/canvas-workspace/sudoers-openhands` (root:root 0440, installed by `oh-provision`) straight
onto `/etc/sudoers`, granting `openhands ALL=(root) NOPASSWD: /usr/bin/apt-get, /usr/bin/apt, /usr/bin/dpkg`
and nothing else — `sudo -n true`, `sudo sh`, `sudo -i`, `sudo cp` and `sudo chown` all fail. This is
knowingly incomplete: `apt-get`/`dpkg` run arbitrary root code via `-o Dpkg::Pre-Invoke::=...` or a crafted
`.deb`'s maintainer scripts regardless of which subcommand sudoers would allow, and no sudoers argument
pattern can tell those apart from a legitimate install — so a room that wants root can still get it through
the very access it needs for real installs. The hooks directory and gitconfig on `/root/.openhands-canvas`
are root-owned and world-readable (`oh-provision` does not re-chown them to uid 10001), so the room's own
uid can read and run its guards but not edit or replace them. How this came about:
[our-rig-notes](docs/instance/our-rig-notes.md#the-commit-at-the-end-of-a-task).

### Worktrees, an independent reviewer, and a key per room

Per-room work happens in a real `git worktree`, not a home-grown one. The canvas's own
`StartConversationRequest.worktree` flag does the checkout itself — the compose file turns it on rig-wide:

```yaml
- OH_CONVERSATION_WORKTREE_ROOT=/workspace/.worktrees   # must be the same path on the application host
- OH_WEBHOOKS=[{"base_url":"http://studio-bridge:8099/hook","headers":{"X-Bridge-Token":"${BRIDGE_TOKEN}"},"event_buffer_size":1,"flush_delay":1.0,"num_retries":3}]
- OH_MAX_CONCURRENT_RUNS=2
```

`OH_CONVERSATION_WORKTREE_ROOT` has to resolve to the same directory on both sides of the mount — a
worktree's `.git` file holds an absolute path, so a tree created on one host is only readable from
another under an identical path. `BRIDGE_TOKEN` is the value the bridge checks against on every inbound
event; keep it in each stack's own `.env`, never as a literal in `compose.yaml` — that file goes into the
mirror. `OH_WEBHOOKS` is what replaced polling: the canvas posts a conversation's events to the bridge
the moment they happen instead of the bridge asking every few seconds, which used to be the majority of
this API's own request volume.

The branch a room's worktree is created on is renamed immediately after creation, before the agent gets
its task: the canvas's own name (`openhands/<uuid>`) becomes `task/<project>-<slug>-<id8>`, both names
kept in the conversation's tags so either can find the room again. `stuck_detection: true` is set at
creation too — the native signal for noticing a stalled conversation.

**An independent reviewer, not the room reviewing itself.** A room's branch can get a fresh, no-topic
reviewer conversation — started from the panel's review button or from Telegram — that reads the diff
with no memory of how the work was done and returns a verdict (a tool call, not a word searched for in
text). That verdict is what gates whether Telegram's merge card offers to merge at all; **merging itself
stays a person's decision in Telegram — there is no merge button in any panel view, by design**. A reviewer
that reports `finished` in under `REVIEW_MIN_SECONDS` (env, default 30) with no verdict tool call is
treated as "hasn't answered yet", not as a silent "asked for changes".

**A LiteLLM virtual key per room.** Dispatch mints one, scoped to that room, so spend is attributed to
the room rather than to one shared key; teardown revokes it. A room without a key still runs — on the
shared key — and says so honestly (`keyed_why_not`) rather than silently claiming attribution it does not
have.

None of this is optional-by-flag for a fresh install: it is what `oh-provision`/`bootstrap.sh` bring up by
default. The one thing worth checking on a fresh rig is that `OH_CONVERSATION_WORKTREE_ROOT` and the
application host's own view of `.worktrees` genuinely agree — a mismatch reproduces the
worktree-that-is-not-a-worktree class of bug.

### Watching the agent's conversations

Four timers on the devtools host. All silent while things are fine.

- `goal-watch` (every 20 min) — **the main one**. A task is given to a conversation as a **goal**
  (`/goal` with a step budget), not as a message: a message buys one turn and the conversation stops as
  soon as it has replied. The watcher reads goal memory (`data/run-snapshots/*.goal.json`), counts `- [ ]`
  in the plans the goal names, and restates the goal while items remain. It walks **memory, not topic
  bindings**, so it sees conversations without a topic. Three cautions, each bought with a failure:
  `409 already running` means "work is happening", not "try again" (`finished` is a turn state, not a task
  state); an error with `retryable: false` is never retried (otherwise watcher and broken conversation spin
  each other); and only **fruitless** attempts are counted, because a limit that punishes runs which are
  making progress stops the work itself.
- `conv-retire` (every 2 hours) — dumps a conversation's trajectory to a file and deletes it. Only
  `finished` (a pause may be waiting for a person), silent for 6 hours, 24 for `error`, the six newest
  are never touched, and without a saved trajectory there is no deletion.
- `mcp-health` (hourly) — asks every MCP server with a **real call** through `/api/mcp/test`, not a
  ping: a server can answer the handshake and deliver nothing.
- `canvas-watch` (every 15 min) — restarts canvas if it has been up for over a day and **no conversation
  is running**. Slowness of the conversation list is not a trigger: it is a sign of load, since while
  several agents take a step the same request takes a minute and between steps a few milliseconds. So the
  tools read state from disk (`/root/.openhands-canvas/agent-canvas/conversations`) rather than through
  the API.

**Conversation storage lives on the host** — `/root/.openhands-canvas/agent-canvas/conversations`, a
volume declared in compose. Recreating the container or updating the image is safe. Retired
conversations sit next to it in `retired/`.

### Two model limits worth knowing

- **Gemini cannot be a mid-chain link.** It does not carry tool-call ids through, and OpenHands tracks
  unclosed calls by them — a conversation switched to Gemini mid-work loses its own calls and dies with
  a `KeyError` on an id. In policy this is `midchain_unsafe: [google]`; the models stay in the
  catalogue.
- **The per-minute limit matters more than the daily one.** Google counts 250k input tokens **per
  minute** and a step can weigh 96k — three steps and stop. So a primary model must fit
  `min_steps_per_minute` steps: `step_context_tokens` × 3. That number is measured, not taken from the
  condenser's window.

Measurements behind both: [our-rig-notes](docs/instance/our-rig-notes.md#two-model-limits).

### Watchers on the gateway host

All of them write to Telegram only when state changes. Schedules are in each timer unit.

- `rig-health` (daily) — checks the proxy config for what used to be caught by hand: identical
  routes (LiteLLM balances between them instead of failing over), a suspiciously small catalogue, links
  with no measured tool call. `chain-audit` runs next to it: are the chain-building rules satisfied.
- `model-daily-cap` (every 30 min) — counts today's requests from `LiteLLM_SpendLogs` and parks a model
  that used up its daily allowance, with a dated refusal; lifts it the next day. Probes the primary
  routes in the same pass.
- `model-widen` (nightly) — measures models nobody measured yet, ordered by capacity.
- `quota-watch` (every few minutes) — reads every provider's allowance where its registry `adapter.quota`
  says (a balance endpoint, a subscription's windows as percentages, a counted day) and writes one file,
  `/etc/litellm/quota-state.json`. The gateway's `quota_gate` pauses a used-up provider until its window's
  reset; the planner, the panel's limits and `quota-replan` read the same file. `paid:` in the policy stays
  the owner's switch.

On the devtools host separately: `state-backup` (every 6 hours, ten copies of bridge state), `oh-skills-sync`
(rule template → generated skills, via `systemd.path`), `oh-context-meter`, `project-map`,
`project-notes`, `shared-map`, `shadow-mirror`, `shadow-snap`, `stacks-backup`, `stack-update`,
`env-backup`. Their schedules on one rig: [our-rig-notes](docs/instance/our-rig-notes.md#section-4c-model-supervision).

### Backing up the guests (hypervisor)

None of the config-mirrors above reach the gateway's Postgres or any container's filesystem. On a rig with
a hypervisor, set up a scheduled backup job for every guest that holds state — the gateway, the devtools
host, the local-model host and the app host:

- a nightly `/cluster/backup` job, one guest at a time, `--mode snapshot --compress zstd`;
- `--script /usr/local/bin/rig-backup-notify` (`devtools-stacks/host-scripts/rig-backup-notify`) as the
  job's hook: it calls `rig-notify` on a `job-abort`/`backup-abort` only;
- `rig-backup-stale-check.timer` (`rig-backup-notify --check-stale --vmids <ids>`) as the belt and
  braces: it notifies if any guest has no archive younger than the limit, and keeps working even if the job
  itself is deleted or `pvescheduler` stops;
- retention sized against the **disk**, not the policy: work out the real compressed size of each guest
  before choosing `keep-last`, and keep any hand-made backup you want to survive outside the storage's
  managed `backup` content so retention never prunes it;
- a copy **off the disk**: if every guest lives on the same drive as the backups, none of this survives
  the drive.

Our numbers and the rationale for them: [our-rig-notes](docs/instance/our-rig-notes.md#backups-on-the-hypervisor).

### Watching the projects' sites

- The hypervisor's weekly container updater (the community `update-lxcs-cron.sh` or its like) must
  **skip the gateway host and the local-model host, and the devtools host**: a dist-upgrade on the gateway
  restarts its Postgres, and the proxy every room needs goes with it; the local-model host runs the model;
  updating `docker`/`containerd` on the devtools host restarts every container at once — Canvas pauses and
  breaks the active conversation, sandboxes stay `Exited`, sites go down. Put their ids in the updater's
  exclude list (`EXCLUDE=` in `/etc/update-lxcs.conf`; list the ids your `/etc/rig.conf` names). Run a
  **pinned local copy** of the updater script from cron, not `curl … | bash` of somebody's branch, and
  refresh the copy deliberately after reading the diff. Update deliberately instead: `rig-update os
  devtools` (and `gateway`, `local-model`, `apphost`) takes a snapshot, waits until no room is running,
  upgrades, checks that no unit failed and every container with a restart policy came back, and rolls
  back to the snapshot if not (section 4a-2). Without unattended-upgrades on those guests it is the only
  thing that gives them OS updates. The manual form is
  `pct exec "$RIG_DEVTOOLS_CT" -- apt-get -o Dpkg::Options::=--force-confold dist-upgrade -y`, when no
  conversation is running.
- `site-watch` (timer on the devtools host, every 5 min) — knocks on the projects' dev domains and writes
  to Telegram only on a **change** of state: down / back up. The list of sites is **written nowhere** — it
  comes from ServerKit via `list_apps`, so a new project is watched automatically and the same tool
  works on any rig with its own domains. A bare domain is tried over http first, and only if
  nothing answers, over https. Everything else has defaults and is changed in `/etc/site-watch.conf`
  (see `.conf.example` next to it): `extra=name domain|URL` for a site ServerKit does not know,
  `skip=name`, plus `mcp=`, `ntfy=`, `chat=`, `bridge_env=`, `bridge_state=` if the services are not at
  the default addresses. If there is nothing to check at all, it warns **once**: an empty watch is
  indistinguishable from a healthy rig. It never brings anything up itself: dev containers deliberately
  have no `restart: unless-stopped`, so a dev server does not come back without someone knowing. What
  was missing was not recovery but finding out — a package update that restarts docker on the application
  host can take every site down for a day without anyone noticing.
- `shared-perms-guard` (timer on the application host, every 5 min) — restores world-read on files in
  the shared project tree. The agent's editor saves through a temporary file with `0600` and `rename`,
  and `rename` does not apply the directory's default ACL; php-fpm (or any server running as another uid)
  cannot read such a file, and a site goes into a 500. The guard **skips** names that look like secrets
  (`key`, `secret`, `token`, `.env`, `.pem`, `password`, `credential`) — otherwise it would open exactly
  what should stay closed. Directories to check live in `/etc/shared-perms-guard.conf`, one per line;
  without the file it uses the default project directory baked into the script, so set it on your rig.
  It goes the other way for one kind of file: a project `.env` that is open to other users (the tree's
  default ACL makes new files `other::rwx`, so they come out 0647) loses the `other` bits and gives its
  group read instead — `secret-group = <name>` in the same config, default `www-data`, php-fpm's worker.
  `shared-perms-guard --secrets` sweeps every `.env` now; `--dry-run` only lists. `rig/secret-files-are-narrow.py`
  does the one-time tightening of the other secret files on the devtools and application hosts (dry run first, `--rollback` undoes it).
- `projects-root-watch` (timer, every 10 min, on the machine that holds the projects root: the app host, or
  the one machine of a single-host rig) — tells you when a project **directory** is gone, emptied, swapped
  for another one, has lost its `.git`, or was moved away (`mv app app_temp` leaves Docker to invent an empty
  `app` as a bind-mount source, and the app restart-loops with nothing failing that anyone watches). It looks
  at the directories, not at a sync client, so it works on a plain directory and with any sync. Projects are
  derived, not listed: every stack under `/opt/stacks` and the top-level directories its compose files mount
  (with no stacks, every directory of the root); a project is watched once it has been seen healthy, and a
  stack you remove from the rig is no longer watched. It notices through `rig-notify` once per **change** and
  once more when everything is in place again. The root is `PROJECTS_WATCH_ROOT`, else
  `APP_HOST_PROJECTS_ROOT`, else `PROJECTS_ROOT`; `PROJECTS_WATCH` adds names, `PROJECTS_WATCH_SKIP` removes
  them; `projects-root-watch --list` shows what it watches, `--forget NAME` drops a project removed on purpose
  from a plain directory. Install with `python3 rig/projects-root-watch-install.py --apply` (dry run first,
  `--rollback` undoes it).
  **Optional sync adapter**, off by default: `SYNC_STATUS_CMD` is any command that reports the state of what
  carries the projects here, and how "broken" is read from it — `SYNC_BROKEN_REGEX` (every output line that
  matches is a broken thing), or `SYNC_BROKEN_JSON` (a dotted path; every truthy value), or neither (a
  non-zero exit status). The answer joins the same notice. Generic: `SYNC_STATUS_CMD='my-sync-check --quiet'`
  (exits non-zero when broken). MEGAcmd: `SYNC_STATUS_CMD='timeout 60 mega-sync --path-display-size=500
  --col-separator=| --output-cols=LOCALPATH,RUN_STATE,STATUS,ERROR'` with the `SYNC_BROKEN_REGEX` of
  [`rig.conf.example`](devtools-stacks/host-scripts/rig.conf.example) (a sync that is not `Running`, or
  reports an error); `--apply --sync-example mega` of the installer adds exactly that to `/etc/rig.conf`.
- What the `serverkit-mcp` key reaches is **listed nowhere**: a stack counts as a project if it has a
  code directory under `$PROJECTS` and its own directory in `/opt/stacks`. Infrastructure on the same
  host (traefik, dnsmasq, rclone, serverkit, proxmox-mcp) has no project directory and stays out of
  reach by construction. A new project needs no configuration. An explicit list can be restored with
  `ALLOWED_APPS` in `/etc/sk-run.conf` if you want an enumerated boundary somewhere.
- The protection is **a list of verbs**, not of names: no metacharacters, a fixed set of operations, and
  no shell through that key. The project-directory check only says what those verbs apply to. MCP tool
  descriptions contain no project names — the model learns them by calling `list_apps`.
- ServerKit will not start an application by itself: its `start`/`wake` call compose only for
  `app_type=docker`, so a project registered as `php` gets a 200 from the API and nothing happens. So
  `sk-run` has the verbs `up` and `restart`, and the `start_app` MCP tool also runs compose after the API
  call and reports it in a separate `compose` field. There is a direct `compose_up` too. The agent can
  bring a site up itself.
- **The bridge is a client of that MCP server too, not just the agent.** The green run that gates a task
  is measured by the bridge itself: it calls `run_tests` with the tree key and no filter and reads
  `exit_code`. So `studio-bridge` must reach `serverkit-mcp`. The containers are on different docker
  networks, so the service name does **not** resolve there — the address is given by `SK_MCP_URL`
  (section 3) and points at the container host and the published port (`http://<host>:8933/mcp`). The
  response arrives as an event stream: for a long call the first body line is not `event:`, so parse every
  `data:` line.
- ServerKit credentials and the host address live in `/opt/stacks/serverkit-mcp/.env` (mode 600); the
  `compose.yaml` only has `${...}` references. An `.env.example` with empty keys sits next to it.
- The server answers to both `run_tests` and `serverkit_run_tests`. Not cosmetic: OpenHands shows the
  model prefixed names and strips the prefix using a list fetched when the conversation starts. Restart
  the MCP container mid-conversation and that list goes stale, the prefix reaches the server, and every
  call returns `Unknown tool: 'serverkit_...'` — which looks like a broken integration while the
  connection is fine.

What went wrong on one rig that made each of these necessary: [our-rig-notes](docs/instance/our-rig-notes.md#sites-permissions-serverkit).

## Choosing models: what to measure, and with what

Three tools, three different questions. Confusing them means choosing a model by a number that means
nothing:

- `model-probe --force <service:model>` — does it answer at all, and how fast, on **two tokens**. Tests
  the route: 404, 429, 503, hangs. Does not test the model.
- `oh-model-bench <alias>...` — four tasks with checkable results: score 0–4 and time. Arguments are
  **LiteLLM aliases**, not `service|model` (otherwise it records junk rows scoring 0).
- `model-value` — divides one by the other: **seconds per solved task**. The one quantity in which
  intelligence and speed can be compared at all.

Chains are built by `model-plan`; editing `config.yaml` by hand is pointless because the next run
rewrites it. `model-plan --apply --write` verifies candidates with live calls itself.

## Triggers: evidence over words

A rule arrived at by measurement: **decisions from evidence; words only where the question is what the
user intends.**

| Decision | Signal |
|---|---|
| which model tier | start on `code`, escalate on events (below) |
| escalate | 5 consecutive tool-schema failures; a stalled conversation |
| condense history | size of the next request (30k+) and "not mid-step" |
| remind of the working rules | the agent called the matching tool (`skill-on-tool` hook) |
| which skill applies | a keyword in the message (`triggers:` in the skill) |
| finished or crashed | conversation status + age of the last event |
| MCP server alive | a probe before creating a conversation |

What stayed word-driven, and why that is right:

- `_CONTINUATION` ("yes", "go on", "keep going") — this is about **intent**: a new task, or an answer to
  the current one. There is no evidence here, only what the person said.
- `LOOP_CLASSES` — classifies **tool error text**. Machine evidence that happens to be strings.
- `_VISUAL_WORDS` — is the task about how a page looks. Intent again; low stakes.

**What was removed.** `TIER_HINTS` — hundreds of word stems in three languages that decided the model for
a **whole conversation**: "figure out" gave the reasoning tier, "make" the coding one. The word is in the
request, the work is not: a task phrased as "have a look" turns out to be a refactor, and the tier is
already chosen. The measured consequence is in [our-rig-notes](docs/instance/our-rig-notes.md#choosing-models-and-triggers).

## Skill hygiene: three ways to become a permanent tax

A skill costs tokens in every request of every conversation, and the file itself does not show it.
Three traps, each of which actually fired:

1. **No `triggers:` means "always".** In this SDK a skill without triggers goes into `<REPO_CONTEXT>` of
   every request. That is how eight plugin skills added 8.7 KB per request until somebody counted.
   Exactly two should be always-on: `00-defaults` and `01-workspace`.
2. **Many triggers are the same thing by a longer road.** A hundred words, ordinary verbs among them, is
   not a trigger. The lint limit is 30.
3. **`vendor/` is scanned too.** Composer packages carry their own `AGENTS.md` and `CLAUDE.md`, and the
   loader walks the project directory and picks them up. Cured with `disabled_skills` in the server
   settings.

`oh-skills-lint` checks all three — run it after every skill edit:

```
oh-skills-lint
  checked SKILL.md: <n> | problems: 0
```

**Write skills with `triggers:`, never `paths:`.** A path rule (fired by a touch on a file glob, not a
keyword) is injected only into that tool observation's `extended_content`, which the condenser's own
`str(fe)` rendering never reads — the rule is invisible to the summariser from the moment it fires and,
once `activated_path_rules` marks it used, is never delivered again either. A `triggers:`-based skill has
no such gap — it re-fires on the next matching message. If a skill on your own projects still carries
`paths:`, convert it; `oh-skills-lint` does not yet fail on this, so nothing stops you from shipping the
bug again.

One more thing, costlier than tokens: **a skill must not contradict `00-defaults`**. If one says "switch
the tier yourself, nobody will do it for you" while the defaults say "the bridge switches, not you", the
agent picks one version or the other each time, and it looks like model instability. Both now say the same
thing: the bridge switches automatically, and `conversation_switch_model(tier, reason)` is for a deliberate
move.

## Steering a conversation: context, goal, model

The problem this exists for: a conversation drags the finished task's history into the next request and
the agent **returns to work already done** — hundreds of reads of the same few files and no edits, a
condensation summary that described the task before last. Numbers:
[our-rig-notes](docs/instance/our-rig-notes.md#steering-a-conversation).

**Condensing in place.** The agent server has `POST /conversations/{id}/condense` — "Force condensation
of the conversation history". History folds into a summary and the conversation stays the same: same
tools, model, sandbox, topic. Cheaper and more convenient than creating a new conversation.

- `/clear <new task>` in Telegram — condense and announce what is next.
- The `clear_context` MCP tool — the same, but called by **the model itself**, so it works in the GUI too.

**Why condensing is not always enough.** The tool set and the model are frozen when a conversation is
created. If the next task needs a browser this conversation does not have, it needs a new one (`/next`
carries the handover). The `clear_context` description says this to the model outright so it does not
try to work around it.

**The `conversation-mcp` stack** (port 8938) — deliberately separate from `serverkit-mcp`: that one is
about the machine running the applications and is replaceable, these tools are about the conversation
itself.

| tool | what for |
|---|---|
| `clear_context(new_task)` | condense history, announce the next task |
| `context_size()` | how much context is spent — worth a look before a long task |
| `list_models()` | six working tiers with their purpose, not 55 aliases |
| `switch_model(tier, reason)` | the model asks for a stronger tier when a step will not go |

Paid tiers require `allow_paid=True` and refuse without it.

**What the bridge does when condensation happens on its own.** The condenser deletes your messages —
there is no "leave this alone" flag in the SDK, it takes a contiguous range by position. So the bridge
keeps your last five instructions **outside** the conversation and restores them verbatim after every
condensation, together with the announced goal (`/task`).

**The `dedupe-reads` hook** (`pre_tool_use`) refuses to read a file the conversation already holds
**byte for byte** — from the third time, comparing sha256, never for a ranged read, and it stops after
ten refusals in a conversation. Comparison by content specifically: size and mtime match when an edit of
the same length lands in the same second, and refusing to read a **changed** file would leave the agent
with a stale copy.

## 5. What to adapt to yourself

- **Default language, if you want one.** The rig always mirrors the language of the request —
  `00-defaults.md` states that mechanism and needs no per-rig edit. The one case with nothing to
  mirror is a room the panel dispatches with no prior message from anyone; if you want a fallback for
  that case, set `DEFAULT_LANG` from the panel's settings page rather than hand-editing a prompt file —
  it lands in `/etc/rig.conf`, and `oh-suffix-patch.py` reads it fresh on every push to fill in the one
  sentence in `/etc/openhands/system-suffix.md` that depends on it. Leave it empty, the default, and
  nothing is asserted at all.
- **A standing instruction for every dispatched room.** The panel's Settings tab has a "dispatch" section
  with a free-text `starting_instruction` field (e.g. "write commits in English", "prefer TypeScript") -
  no file edit needed. It is folded into the create request's `agent_settings.agent_context.system_message_suffix`
  fresh on every dispatch, from either path (the panel's own `dispatch_task()` or the Telegram bridge's
  `canvas_agent_settings()`, which reads a mirrored copy off the bridge's own data volume) - never written
  back, so it never fights `oh-suffix-patch.py`'s own writes to that field. Leave it empty and nothing is
  added.
- **The workspace description.** Do not edit `01-workspace.md` by hand: it is generated from
  `/usr/local/share/oh-skills/01-workspace.md.tmpl` by `oh-workspace-skill`, which scans `/workspace`,
  reads the stack from `composer.json`/`package.json` and puts real names into the examples (your `my-app`,
  `my-lib`, not ours). The same scan produces the triggers for the `project-selection` skill.
- **The git ban.** The `deny-git-writes.py` hook rejects `commit`/`add`/`push` before they run. If your
  policy differs, edit the hook rather than the rule in prose: a model breaks prose, not a hook.
- **Tool sets.** `TOOL_PROFILES` in `bridge.py`: `full`/`backend`/`frontend`/`lite`. Each topic picks one
  with `/tools`. Not cosmetic: a full tool set is tens of thousands of tokens on every request, a small
  one a third of that.
- **Model tiers.** The aliases `plan`/`code`/`review`/`bulk` must exist in LiteLLM. The bridge walks a
  conversation through plan → code → review and escalates when tool calls start failing.

## 6. Checking that it works

```bash
oh-verify-infra                     # containers, backends, keys, working directories
```

```bash
rig-inventory                       # from the hypervisor: every machine in one report
rig-inventory --all                 # including what is fine
```

`rig-inventory` shows per machine: how many containers run and which are stopped, which timers are
**ours** (system ones filtered out) and whether any failed, how many scripts and working copies there
are. Separately: scripts **nothing references** — no unit, cron or other script names them. (It asks the
guests it was written with; on a rig whose ids differ, see the task named in section 3.)

That list is not "delete all of this". Half of it is tools meant to be run by hand (`model-advise`,
`model-refresh`). But every genuinely dead file shows up there: a second copy of a watcher with no timer,
or a script replaced by another. Both cost time — edits go into a file nothing executes.

The collector `rig-inventory-local` sits on each machine and returns JSON; the application host also
writes it into the shared tree, because its guest agent goes quiet periodically and then the report is
taken from there with a note about its age.

Then in Telegram: `/id` (the bot answers — token and allowlist are right), `/new` in a fresh topic
(creates a conversation), `/tools` (the tool set), `/tier` (tiers are visible — LiteLLM is reachable).
If the agent answers in the wrong language, `oh-apply-config` was not run or the suffix did not get
distributed.

## 7. What this rig does not do for you

- does not mount MEGA or create the mirror — that is a precondition, not a step;
- does not create DNS or traefik routes for dev domains;
- does not clone projects into `/workspace`;
- does not issue tokens: the bot, LiteLLM and the providers are registered by hand.

## 8. Files worth reading before you start

- `devtools-stacks/host-scripts/rig.conf.example` — every install-config key, with its meaning.
- `tests/test_bootstrap_lays_the_parser_before_the_config_is_read.py` — a clean install from an empty
  system root, end to end: what the ordering of `bootstrap.sh` and `oh-provision` must be.
- `docs/setup.md` — how it all works inside and why it is that way; every measurement the rules rest on.
- `docs/models/providers.md`, `docs/models/models.md` — free providers, limits, which model for what.
- `agent-rules.md` — the rules the agent works by, and why each appeared.
- `log.md` — a chronology of changes; useful when something behaves oddly after an update.
- `docs/instance/our-rig-notes.md` — what one real rig measured and what went wrong on it.
- `rig/mcp/README.md` — `rig-ops`, the MCP server that lets Claude Code on the operator's own machine
  read the panel, tail logs, check gateway lanes/errors and deploy parity, and act (dispatch, patch,
  triage proposals) over stdio instead of ad-hoc ssh one-liners.
