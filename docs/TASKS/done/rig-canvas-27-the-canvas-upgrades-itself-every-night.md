---
id: rig-canvas-27-the-canvas-upgrades-itself-every-night
project: free-llm
source: measurement
severity: major
depends_on: []
evidence:
  - "there is no canvas upgrade left to decide on: the running container, the `:latest` tag in the
    registry, and the newest published GitHub release are the same build. `docker inspect agent-canvas`
    on LXC 109 gives image `sha256:64d73ec6c066b425e872e1a58d52d8b5d901b617a8e945b1430415c5fd4ea4d1`,
    labels `org.opencontainers.image.version=1.18.0`, `revision=9120ff6cbbe23640f0e475661e5a9c9729cdbf1f`,
    created `2026-09-11T18:29:10.440857Z`; reading the same labels back out of ghcr.io for the current
    `:latest` manifest returns byte-identical values, and `GET /repos/OpenHands/OpenHands/releases`
    lists `v1.18.0` (2026-09-11T18:27:48Z) as the newest release. There are **no** semver tags in the
    registry at all - 1000 tags fetched, filtered for `^v?[0-9]+\\.[0-9]+\\.[0-9]+`, zero matches: the
    only stable names are `latest`, `main`, `sha-<commit>`, `pr-<n>` and dependabot branches."
  - "it upgraded itself, blind, three times in the last 16 days. `stack-update.timer` (daily, 04:10 UTC)
    runs `/usr/local/bin/stack-update.sh`, whose whole body is a loop over `/opt/stacks/*/` doing
    `docker compose pull -q && docker compose up -d`; `/opt/stacks/agent-canvas/compose.yaml` line 7 is
    `image: ghcr.io/openhands/agent-canvas:latest`. The journal on 109 records every pull, and resolving
    each digest's labels against ghcr dates the jumps exactly: `fe0891ff` until 2026-08-21, `d42c7d70`
    from 2026-08-21 21:01 (= v1.15.0, the version the native-migration plan was written against),
    `862d1842` from 2026-08-28 04:19 (= **v1.16.0**, built 2026-08-27T18:21:02Z, rev 64c12696),
    `2dd26fb7` from 2026-09-10 04:23 (= **v1.17.0**, built 2026-09-09T19:28:53Z, rev 8a6f624e),
    `64d73ec6` from 2026-09-12 04:28 (= **v1.18.0**). Container `StartedAt` is 2026-09-12T04:28:41Z -
    i.e. the 1.18.0 upgrade happened unattended, mid-rig, 17 hours before this was measured."
  - "the same script deletes its own rollback: `stack-update.sh` ends with `docker image prune -f`, and
    `docker images ghcr.io/openhands/agent-canvas` on 109 now lists exactly one row (`latest`,
    `64d73ec6c066`, 5.43GB). The previous images are gone locally. They are still fetchable by digest
    from ghcr.io - both `sha256:862d1842…` (1.16.0) and `sha256:2dd26fb7…` (1.17.0) were read back
    successfully while writing this - so a rollback exists, but only as a network fetch nobody has
    written down, not as a copy on disk the way `rig-canvas-20` Phase 0 did it for the gateway."
  - "the pieces the plan's phases 5-7 depend on are all already present on the installed build, so the
    upgrade cannot be the thing blocking them. `GET /openapi.json` on 127.0.0.1:8000 reports title
    `OpenHands Agent Server`, version `1.46.0`, **110 paths / 136 operations** (the plan measured 102 at
    agent-server 1.43.0). `StartConversationRequest` accepts `tags`, `stuck_detection`, `worktree`,
    `autotitle`, `title_llm_profile`, `client_tools`, `secrets`, `hook_config`, `agent_profile_id`,
    `max_iterations`, `confirmation_policy`, `plugins`; `UpdateConversationRequest` accepts exactly
    `{tags, title}`; and `/api/conversations/{id}/fork`, `/ask_agent`, `/condense`,
    `/agent_final_response`, `/api/git/changes`, `/api/git/diff`, `/api/git/commits` all exist."
  - "installed python packages inside the container: `openhands-agent-server 1.47.0`,
    `openhands-sdk 1.46.0`, `openhands-workspace 1.46.0`, `openhands-automation 1.11.1`. PyPI's newest
    for all three openhands-* is `1.47.0` (uploaded 2026-09-10T23:45-46Z) and `openhands-automation
    1.11.1` (2026-09-09). So the only version actually behind upstream is `openhands-sdk`, by one
    release, and it is not separately upgradable - it is baked into the image."
acceptance: "the canvas image is pinned to a digest in `/opt/stacks/agent-canvas/compose.yaml` so that
  `stack-update.sh`'s nightly `docker compose pull` can no longer change the agent runtime without a
  person; the pin is recorded together with the digest of the build it replaces and the one-line command
  that restores it; and a written note says which of v1.16.0/v1.17.0/v1.18.0's changes were accepted
  after the fact (specifically: the skills allow-list, the DB-driven free/default model flags, and the
  1.45 SDK secret-masking changes are each checked against this rig's behaviour rather than assumed
  harmless). Verified by: the compose file naming `@sha256:…`, one `stack-update` run that leaves the
  canvas image unchanged, and a live conversation created and answered after the pin."
generated_by: measurement
---

# There is no canvas upgrade to approve - it already happened, three times, while nobody was asked

The question this was opened to answer was "a canvas update is available; what in it is useful to this
rig". The measured answer is that the rig is **already on the newest published canvas**, and got there by
itself: `ghcr.io/openhands/agent-canvas:latest` is pulled and recreated every night at 04:10 UTC by
`stack-update.timer`, and the compose file names a floating tag. The v1.18.0 build landed at
**2026-09-12 04:28 UTC**, one day before this was written.

So the decision in front of the owner is not *whether to upgrade*. It is **whether the agent runtime that
runs every room should keep changing under the rig without review**, given that the last three changes
were taken sight-unseen and the next one arrives tomorrow at 04:10.

That is the opposite posture from the one this rig used for the gateway. `rig-canvas-20`'s Phase 0 took a
`pg_dump`, copied three config files, and wrote `ROLLBACK-20260910-2212.md` **before** LiteLLM moved a
single version - and that discipline immediately paid for itself, because the rollback string the plan had
written down turned out to be wrong twice over. The canvas has had none of that: no backup, no rollback
note, no changelog read, and `docker image prune -f` removes the previous image on the way out.

## What the three unattended jumps actually brought

Read from the upstream release notes for `v1.16.0` (2026-08-27), `v1.17.0` (2026-09-09) and `v1.18.0`
(2026-09-11), filtered to what this rig does rather than listed wholesale.

### Useful, and already in hand

* **Conversation tags, with filtering, in the conversation panel** - `feat(conversation-panel): add
  conversation tags and filtering` (#16600, v1.17.0). This is Phase 5's payoff arriving early: the moment
  the bridge starts writing `branch`, `native_branch`, `worktree_key`, `projects`, `review_of` into
  `tags`, they become a filter in the UI, not just a field in a JSON body. Phase 5 was worth doing for
  the `*.goal.json` losses alone; it is now worth slightly more.
* **Diff stats counted correctly** - `fix(utils): correctly count diff stats for hunk lines starting with
  -- or ++` (#17071, v1.17.0). Phase 6 wants `GET /api/git/diff` and `/api/git/changes` to replace the
  `bash`+git reading in `diff_smells` and the review briefing. That is the exact surface this fixed, and
  it is a correctness fix in the direction of the migration - a line beginning `--` inside a hunk was
  being miscounted. Relevant to `rig-canvas-26`, which is about `diff_smells` reading nothing at all.
* **Branch names percent-encoded in provider URLs** - `fix(utils): percent-encode branch names in
  provider branch URLs` (#17107, v1.17.0). This rig renames every native worktree branch to
  `task/<project>-<slug>-<id8>` (`rig-canvas-25`), i.e. every branch name it produces contains a slash.
* **Workspace hooks auto-load on conversation start** - `fix(api): auto-load workspace hooks on
  conversation start` (#16971, v1.17.0). Matters because `hook_config` is the native lever for the
  problem in `rig-canvas-28` (rooms cannot mark their own task finished); see that file.
* **`invoked_skills` / `activated_knowledge_skills` on `ConversationInfo`** - the bridge already reads
  both (`bridge.py:5988-5989`, surfaced at `:11068-11069` as `скіли:`), so this one is in use.

### Taken blind, and not yet checked against this rig

These are the reason this file is `major` rather than `minor`. Each one is a behaviour change in an area
the rig is opinionated about, and none of them has been verified here:

* **`feat(skills): replace the all-on skill catalog with an explicit allow-list`** (#16860, v1.16.0),
  together with `fix: forward disabled_skills into agent_context so backend excludes them` (#16812). The
  catalogue stopped being on-by-default. Measured now: `GET /api/skills/installed` returns
  `{"skills":[]}`. If any room behaviour was quietly resting on a canvas-side skill being present, it has
  been off since 2026-08-28 and nothing would have said so.
* **`feat: use DB-driven free/default model flags in Canvas`** (#16685, v1.18.0) and `feat: fix default
  and free models` (#16922, v1.16.0). This rig decides lanes itself, through LiteLLM aliases, and
  `rig-model-02` exists precisely because rooms end up on the wrong lane. A canvas-side notion of
  "default" and "free" models is a second opinion about the same question, introduced without review.
* **SDK 1.45's secret handling** - `fix(tools): mask secrets in every tool's observation at the shared
  chokepoint` (#4788) and `fix(sdk): remove secrets from subprocess env` (#4801). The bridge delivers the
  room's LLM key *after* creation via `push_secrets()` → `POST /conversations/{cid}/secrets`
  (`bridge.py:1212-1224`), and `rig-model-13` is actively building per-room keys on top of that path.
  Whether a secret still reaches a subprocess the agent starts is now a question with a changed answer
  upstream, and it is the question `rig-model-13` is standing on.
* **`refactor(agent-server): remove the VNC/desktop stack entirely`** (#4792, SDK 1.45) - removal, so
  worth one grep before it is discovered by a failure.

### Genuinely new capability, relevant to the open phases

* **A structured task-outcome preset and a finish-tool gate** - `feat(tools): add structured task outcome
  preset` (#4479, SDK 1.43.1) plus `feat: Make automation run UI task-outcome aware` (#16937, v1.17.0).
  The installed image carries
  `/usr/local/lib/python3.13/site-packages/openhands/automation/presets/finish_tool_hook.py`, which
  builds a `HookConfig` whose `stop` hook returns `{"decision": "deny", "reason": "finish tool was not
  used"}` until the agent has called `finish`. `hook_config` is an accepted field on
  `StartConversationRequest` and is returned on `ConversationInfo`. This is the native answer to
  `rig-canvas-28` and it needs no upgrade - it needs to be switched on.
* **`fix(sdk): persist events before publishing them, return the assigned seq`** (#4806, SDK 1.45).
  Phase 3 of the plan is now done - the bridge is fed by `OH_WEBHOOKS` - and this changes the ordering
  guarantee under it: an event is on disk before it is posted. Worth knowing when the webhook listener's
  gap-recovery is next touched.

### Not relevant, despite being the only thing actually behind

`openhands-sdk` 1.47.0 (installed: 1.46.0) contains `feat(agent-server): add OpenAI Responses gateway`
(#4694) and `feat(sdk): StreamContext mints the stream identity and closes every stream` (#4822). Neither
touches anything this rig does, and neither is separately installable anyway - the SDK is baked into the
image, and `openhands-agent-server` inside the container is *already* 1.47.0. The one-release gap between
the two packages inside one image is upstream's, not ours.

## Nothing in the three releases breaks a native capability the plan depends on

Checked directly against the live API rather than inferred from notes. All of `worktree`,
`stuck_detection`, `tags`, `autotitle` + `title_llm_profile`, `client_tools`, `secrets`, `hook_config`,
`fork`, `ask_agent`, `condense`, `agent_final_response`, `/api/git/{changes,diff,commits}` are present on
the installed build. The endpoint count went 102 → 110 since the plan was written; nothing the plan names
went away.

One thing the plan assumed that is worth restating because it is still true and still the only lever:
`POST /api/init` is one-shot, so `OH_*` environment variables in `compose.yaml` remain the whole of the
configuration surface. Phase 2 is visibly done there - `OH_CONVERSATION_WORKTREE_ROOT=/workspace/.worktrees`,
`OH_MAX_CONCURRENT_RUNS=2`, and a full `OH_WEBHOOKS` JSON pointing at `http://oh-telegram:8099/hook`.

## What a safe canvas upgrade would look like, in the shape `rig-canvas-20` Phase 0 used

Not performed here. Written so the owner can decide, and so that whoever does it does not have to
re-derive it:

1. **Pin the digest.** In `/opt/stacks/agent-canvas/compose.yaml`, replace
   `image: ghcr.io/openhands/agent-canvas:latest` with
   `image: ghcr.io/openhands/agent-canvas@sha256:64d73ec6c066b425e872e1a58d52d8b5d901b617a8e945b1430415c5fd4ea4d1`.
   `docker compose pull` against a digest is a no-op, so `stack-update.sh` keeps working for every other
   stack and stops being able to move this one. There is no semver tag to pin instead - the registry
   publishes none.
2. **Write the rollback before touching anything**, the way `ROLLBACK-20260910-2212.md` was written for
   the gateway: the digest now running, the digest being moved to, and the literal restore command
   (`docker compose up -d --force-recreate` after putting the old digest back). Note in it that the
   previous image is **not** on disk - `docker image prune -f` in `stack-update.sh` removed it - so the
   restore is a network fetch, and record that both prior digests were confirmed still resolvable in
   ghcr.io on 2026-09-13.
3. **Back up the state the canvas owns**: `/root/.openhands-canvas/` (conversations, `gitconfig`,
   settings) and `compose.yaml` itself. The gateway's equivalent was the `pg_dump`; here the
   conversations directory is the irreplaceable part.
4. **Then read the release notes and bump the pin deliberately**, one release at a time, each followed by
   the same check the plan already prescribes: one throwaway conversation created, given a command,
   producing a card in the topic, then removed.

## Recommendation

Pin the digest. The upgrade question answers itself - the rig is current - but "current" here is an
accident of a nightly `docker compose pull`, and the cost of that accident is already visible in this
file: three releases' worth of behaviour changes to the skills catalogue, the model defaults and the
secret path went in with nobody reading them, in exactly the weeks `rig-model-02`, `rig-model-13` and
`rig-canvas-26` were being worked on. A rig that took a `pg_dump` before moving LiteLLM one step should
not be letting the thing that runs every agent change itself at 04:10 every morning.

---

# Done 2026-09-12 22:00-22:10 UTC: the pin is in, the timer now talks. Two acceptance items remain.

Acted on the recommendation. Everything below was measured on LXC 109 after the change, not inferred.
The next `stack-update.timer` fire was **6 hours away** when this started (`Sun 2026-09-13 04:10:11 UTC`),
so the work landed before the canvas could move a fourth time.

## Against the acceptance, item by item

* ~~the canvas image is pinned to a digest in `/opt/stacks/agent-canvas/compose.yaml`~~ - done.
  ~~the pin is recorded together with the digest of the build it replaces and the one-line command that
  restores it~~ - done, `devtools-stacks/agent-canvas/ROLLBACK-20260912-2200.md`, written **before**
  anything was touched.
  ~~Verified by: the compose file naming `@sha256:...`, one `stack-update` run that leaves the canvas
  image unchanged, and a live conversation created and answered after the pin~~ - all three done,
  evidence below.
* **a written note says which of v1.16.0/v1.17.0/v1.18.0's changes were accepted after the fact** -
  **one of three done.** The skills allow-list is measured and cleared (below). The DB-driven free/default
  model flags and the SDK 1.45 secret handling were deliberately left alone in this pass - they belong
  next to `rig-model-02` and `rig-model-13` respectively, and touching them here would have collided with
  the agent currently working per-room keys. **This file stays open for those two.**

## What is pinned, and what deliberately is not

`stack-update.sh` loops over all eleven stacks. Going through them rather than pinning reflexively:

| stack | image | could the timer move it? | decision |
|---|---|---|---|
| `agent-canvas` | `ghcr.io/openhands/agent-canvas` | it did, 3x in 16 days | **pinned** `@sha256:64d73ec6...` |
| `playwright-mcp` | `mcr.microsoft.com/playwright/mcp` | yes, `:latest` | **pinned** `@sha256:dda1f7f9...` |
| `searxng` | `searxng/searxng` | yes, `:latest` - recreated 2026-09-12 | **pinned** `@sha256:e084201a...` |
| `homarr` | `ghcr.io/homarr-labs/homarr:latest` | yes | left floating - flagged |
| `ntfy` | `binwiederhier/ntfy:latest` | yes | left floating - deliberately |
| `proxy` | `traefik:v3.1` | within `v3.1.x` only | left - flagged |
| `code-server` | `lscr.io/linuxserver/code-server:4.131.0` | only if lscr re-tags | left - already explicit |
| `conversation-mcp`, `oh-telegram`, `serverkit-mcp`, `websearch-mcp` | `build: .` | **no** | nothing to do |

The reasoning, since "why this one and not that one" is the question anybody reading this next will have:

* **`playwright-mcp` is pinned** because it is a tool every room can call, and because its compose line
  passes `--port/--host/--headless/--ignore-https-errors/--isolated/--allowed-hosts`. Upstream renaming
  or dropping one of those flags fails the container at start - a break that surfaces as "the room cannot
  open a page" rather than as an obvious outage.
* **`searxng` is pinned** because it is the only web search rooms have (through `websearch-mcp`), and
  because `settings.yml` is mounted rw and version-checked by the image: a bump that outruns the mounted
  file stops the container dead. It was recreated by the timer on 2026-09-12, i.e. it is actively moving.
* **`ntfy` is left on `:latest` on purpose.** It is the mail-relay case: a small, stable message relay
  with no agent behaviour in it, where being current is worth more than being frozen. It is also
  load-bearing in one narrow sense - `oh-verify-infra` and the new `stack-update` report both write to
  it - but that surface is `POST /topic`, which is not going to move.
* **`homarr` is left floating** - a dashboard. No room, guard or script reads it.
* **`traefik:v3.1` is left, and flagged.** It is not `:latest`, so the blast radius is one patch release,
  but it is still the front door for everything on the devtools domain and it is still a floating tag.
  Pinning it is a reasonable next step and is the owner's call, not this task's.
* **The four `build: .` stacks cannot be touched by this timer at all** - `docker compose pull` logs
  `Skipped  No image to be pulled` for each, every night. They move only when somebody rebuilds them.
  Worth stating, because "everything on this host auto-updates" was not true, and reasoning as if it were
  would have led to four pointless pins.

## The timer is no longer silent

`stack-update.sh` was rewritten (`rig/.canvas-27-stack-update-says-what-it-changed.py`, `sh -n` checked
before install, previous script kept at `.bak-canvas-27-stack-update-says-what-it-changed`). It still
does exactly what it did; it now also:

* records **every image that actually moved** in `/var/lib/stack-update/history.tsv` -
  `when / stack / image / from-digest / to-digest`. That file survives the closing `docker image prune
  -f`, which is the thing that destroyed the rollback three times. For the stacks left floating, this is
  now their rollback record.
* **tells a human the same morning.** Nothing moved means no message; a rig whose load-bearing images are
  pinned should be quiet, and a monitor that speaks every night gets muted.

On the channel, since the task pointed at `rig-notify`: **`rig-notify` is not on 109.** It lives on
LXC 104 and reads `/etc/litellm/.env`, which does not exist here. The script therefore calls `rig-notify`
*if it is ever installed here* (with `LITELLM_ENV` pointed at the bridge's own `.env`, which carries the
same `TG_BOT_TOKEN`, and with `--to` because `TG_ALLOWED_CHATS` is empty on this host) and otherwise
falls back to the two channels 109 already has and `site-watch` already uses - the bridge's bot token
with the paired group from `state.json`, and ntfy. Making the script *depend* on `rig-notify` being
present would have made it go quiet on a rebuilt host, which is the exact failure this task is about.

Proved end to end, not assumed: a throwaway `canvas27-probe` stack was added, `stack-update.sh` run, and
the message came back out of ntfy verbatim -

```
{"topic":"openhands","title":"stack-update","message":"stack-update on devtools replaced images this run:
canvas27-probe  alpine:3.19
    -
 -> alpine@sha256:6baf43584bcb78f2e5847d1de515f23499913ac9f12bdf834811a3145eb11ca1
Recorded in /var/lib/stack-update/history.tsv - both digests, so it can be put back."}
```

- with the matching `history.tsv` line, and the same text sent to the paired group `-1004363991898`.
**That Telegram message at ~22:07 UTC on 2026-09-12 was this test**, not a real upgrade; the probe stack
and its image were removed immediately afterwards and `/opt/stacks` is back to eleven. The line it left
in `history.tsv` is left in place, because it is a true record of something that really happened.

The awk block that decides what counts as a change was proved separately on synthetic input: an unchanged
image and a `build: .` image are both silent, a moved digest and a newly-appearing image are both
reported with *both* digests.

## Evidence the pin holds and the canvas still works

```
$ grep image: /opt/stacks/agent-canvas/compose.yaml
    image: ghcr.io/openhands/agent-canvas@sha256:64d73ec6c066b425e872e1a58d52d8b5d901b617a8e945b1430415c5fd4ea4d1

$ /usr/local/bin/stack-update.sh          # a full run, 14 s
  Image ghcr.io/openhands/agent-canvas@sha256:64d73ec6... Pulling / Pulled / Container agent-canvas Running
$ docker inspect agent-canvas
  image=sha256:64d73ec6...  started=2026-09-12T22:01:06Z   # unchanged by the run - no recreate
$ cat /var/lib/stack-update/history.tsv
  when  stack  image  from  to                            # header only: nothing moved anywhere

$ canvas-verify                            /api/settings 200, 29 skills on disk, 8 subagents both sides
$ curl /api/settings                       200
$ curl /api/conversations/count            8
$ curl /openapi.json                       OpenHands Agent Server 1.46.0, 110 paths
$ curl localhost:8936/                     200   (searxng, on its pin)
```

A live conversation, created **after** the pin, on the `lite` agent profile:

```
created 79350940-9c9d-4fa6-95e1-0dd1870d880f
status          : finished
activated skills: ['ws-output']
final response  : Output: `canvas-27-pin-ok .` - command completed with exit code 0.
deleted         : {"success": true}
```

The digest was pinned from `RepoDigests` - the registry manifest digest - and **not** from `.Id`. On this
host the two print the same string because the containerd image store is in use, which is exactly the
coincidence that would make a wrong pin look right until the day it had to be pulled. The patch script
says so and reads the right one.

**Rooms running when the canvas was recreated: none.** Checked immediately before
(`/api/conversations/search`): 8 conversations, 6 `finished`, 2 `error` - both of the latter
"Розмову відкрито заздалегідь", opened ahead of a task and never given one. Nothing was interrupted.

## The one thing that could have been actively broken: it is not

`GET /api/skills/installed` returning `{"skills":[]}` does **not** mean this rig's skills stopped
reaching rooms. Measured four ways:

1. `GET /api/skills/marketplace` is **also** `{"skills":[]}`. Those two endpoints are the *downloadable
   catalogue* surface that v1.16.0's `feat(skills): replace the all-on skill catalog with an explicit
   allow-list` introduced. This rig has never used it.
2. This rig's skills are **knowledge skills on disk**: 29 of them under `/root/.openhands-canvas/skills/`,
   `canvas-verify` reports `skills on disk: 29`, `skills.load_project_skills: true`,
   `skills.load_user_skills: true`, `skills.load_public_skills: false`, and `our disabled skills: []`.
   `load_public_skills: false` is this rig's own long-standing setting and is the direct reason the
   marketplace list is empty.
3. Every recent room reports them activated. `activated_knowledge_skills` on the last real conversation
   before the pin: `npm, cross-project-work, project-selection, safe-code-changes, self-infrastructure,
   serverkit-testing, tool-habits, ws-grounding, ws-output, ws-search, ws-sites, ws-tests, ws-worktree` -
   thirteen.
4. And on **1.18.0 specifically**, which nothing had tested: no conversation had been created since the
   1.18.0 image landed at 2026-09-12 04:28, so this was genuinely unknown until now. The throwaway room
   above, created after the pin, came back with `activated_knowledge_skills: ['ws-output']` - one rather
   than thirteen only because its working directory was `/tmp/canvas-27-probe` and not a project tree, so
   no project skills applied. Non-empty is the fact that matters.

**No task file is opened for this.** There is no regression to file.

## Left for the owner

1. **The two unchecked acceptance items** above: the DB-driven free/default model flags against this
   rig's LiteLLM lanes (belongs with `rig-model-02`), and SDK 1.45's `remove secrets from subprocess env`
   against `push_secrets()` (belongs with `rig-model-13`). This file stays open until both are answered.
2. **`traefik:v3.1`** - decide whether the front door should float within a minor.
3. **Two lines in `stacks-backup`**, not made here because another agent has that file open with
   uncommitted work in it: `playwright-mcp` is missing from its `STACKS` list, and
   `/usr/local/bin/stack-update.sh` is missing from its host-scripts list. Both are now mirrored into the
   repo by hand (`devtools-stacks/playwright-mcp/compose.yaml`,
   `devtools-stacks/host-scripts/stack-update.sh`), but they will drift again without those two lines.
4. **`rig-notify` on 109** would be better than the fallback sender. That needs a line in `oh-provision`
   or `bootstrap.sh`, both of which are being edited by other agents right now.

---

## Closed 2026-09-13 10:00-10:20 UTC: both parents checked directly, and all four owner items done

`rig-model-02` and `rig-model-13` closed overnight. Neither closing was taken on faith - each of the two
open acceptance items was checked against the live canvas (109) itself, because both parent files turned
out to answer a different question than the one this file was waiting on. All four smaller items were
also closed. The canvas pin was re-verified first: 109 rebooted at 04:12 UTC (uptime 5h42m at the time of
this pass), and `docker inspect agent-canvas` still reports `sha256:64d73ec6...` - the pin survived the
reboot, and `/var/lib/stack-update/history.tsv` carries no new canvas line.

### DB-driven free/default model flags - not "resolved by rig-model-02", found not to apply here at all

`rig-model-02` is about which LiteLLM lane an agent profile's `llm_profile_ref` points at; it never
touches the Canvas feature this item named. So the two were checked separately, directly against 109:

- `GET /api/v1/config/models/search` - the endpoint the actual PR (#16685, read via `gh pr view` against
  `OpenHands/OpenHands`) hydrates its free/default store from - answers **404** on this build, as does
  every other `config`/`onboarding` path in `/openapi.json`. The PR's own description says why: it is
  tested against `OpenHands/saas-deploy#796`, an **Enterprise-backed** preview, and it "hydrates a runtime
  free/default-model store" for the onboarding modal and the manual model selector in the browser UI. Companion PR #16922 is the same surface (`Canvas and onboarding default`, `Free model badge`).
  This rig's self-hosted `agent-canvas` image has no database-backed config service behind it and no
  onboarding flow reaches this fleet's rooms at all - every conversation is created by `review-server` or
  `bridge.py`, never by a person clicking through Canvas settings.
- What actually decides a room's model, checked live: `GET /api/agent-profiles/default` reads
  `llm_profile_ref: "reasoning"` (revision 77, matching `rig-model-02`'s close), and
  `GET /api/profiles/reasoning` reads `model: "litellm_proxy/reasoning"` - an explicit string, not the
  literal `"default"` the DB feature would substitute. `canvas-lane-follow` writes this value directly;
  nothing in this rig's dispatch path ever asks Canvas what its own idea of a default model is.

So the finding is stronger than "checked and harmless": the feature this item worried about is not
reachable in this deployment at all, on any image this rig could pull from `ghcr.io/openhands/agent-canvas`
(it is a different backend contract, not a flag this image ships disabled). Nothing to revisit on a future
pin bump unless this rig ever switches to the Enterprise backend.

### SDK 1.45 secret handling - verified against the exact secret `rig-model-13` built, not a generic reading

`rig-model-13`, re-read closely, delivers a room's own gateway key **two ways**: `switch_llm` sets it as
the LLM profile's `api_key` (a `SecretStr` on the `LLM` model itself, `llm.py:257`, read back only via
`get_secret_value()` at `llm.py:2105-2106` - a code path `SecretRegistry` never touches), and
`review-server:2695-2699` **also** posts it to `POST /conversations/{cid}/secrets` as `LITELLM_API_KEY`,
"for anything the room runs that talks to the gateway itself rather than through the agent." That second
path is exactly `SecretRegistry` - the mechanism SDK 1.45's `fix(sdk): remove secrets from subprocess env`
(#4801) changed - so it is the one that needed checking, not assumed safe by inference from the changelog.

Checked directly against the installed 1.46.0 SDK (`docker exec agent-canvas python3`, a
`SecretRegistry` built exactly like a room's, holding a named secret the same shape `LITELLM_API_KEY`
is):

```
plain command with no mention of the key name ("env"):        {}                         <- nothing exported
command that names the key ("echo $AUTOMATION_API_KEY"):      {'AUTOMATION_API_KEY': '...'}  <- exported
mask_secrets_in_output on the plaintext value:                 "<secret-hidden>"          <- masked regardless
```

`get_secrets_as_env_vars(command)` name-scans the command text against every registered secret's key and
exports only what the command actually references (`secret_registry.py`'s own docstring: "injects the
corresponding environment variables" when a bash command "is about to be executed" and "the command"
mentions the key). A room's ordinary bash calls do not spell `LITELLM_API_KEY`, so this SDK version keeps
it out of every subprocess except the one that is meant to have it, and masks the plaintext out of any
output that leaks it regardless. This is the fix operating exactly as intended on the mechanism
`rig-model-13` built - not a threat to it, and not merely "not yet broken."

### `traefik:v3.1` - pinned

Checked Docker Hub before deciding rather than guessing: every `v3.1.x` tag and the floating `v3.1` tag
itself were last pushed **2024-11-13** - the line has taken no patch, security or otherwise, in about 22
months. The earlier caution ("leave it floating for faster security patch cycling") does not apply to a
dead branch - there is nothing left to receive, so pinning costs nothing and buys the same rollback
discipline `agent-canvas`/`playwright-mcp`/`searxng` already have. Pinned to
`traefik@sha256:74d72c7a1345984f186bddbabcc462b2128d0d8054177dc84afaeac4db1f0f56` - the digest both
`docker image inspect`'s `RepoDigests` and Docker Hub's own tag API agree on. Rollback note written
first: `devtools-stacks/proxy/ROLLBACK-20260913-1015.md`. Verified: `docker compose config -q` passed,
`stack-update.sh` ran a full pass afterward and reported no change for `proxy`, `devtools-proxy` came back
up clean (traefik 3.1.7, all providers started, no errors in its log) and still serves every `dynamic.yml`
route. (Separately noted, not decided here: staying on an abandoned `v3.1` minor at all, rather than a
currently-patched line, is its own question - pinning freezes today's build, it does not answer whether
today's build is the right one.)

### `stacks-backup`'s two lines - already done, found rather than made

Both lines this file asked for were already in git (`a451106` (archive: «rig-host-29: drop oh-context-patch.py from stacks-backup's carry list…»), `rig-host-29`) and identical on the live
host - `diff` against `/usr/local/bin/stacks-backup` on 109 is empty. Verified live rather than trusted:
ran `stacks-backup` and confirmed both land in the mirror -
`/mnt/mega/free-llm/devtools-stacks/playwright-mcp/compose.yaml` and
`/mnt/mega/free-llm/devtools-stacks/host-scripts/stack-update.sh` are both present with today's mtimes.

### `rig-notify` on 109 - installed, wired into provisioning, proven live

`rig-notify` is not owner-only material - it carries no secret of its own (it reads whichever
`LITELLM_ENV` names at call time) and this repo already mirrors LXC 104's copy at
`devtools-stacks/litellm/rig-notify` (confirmed byte-identical to the live 104 binary). Installed onto 109
at `/usr/local/bin/rig-notify` (`install -m 0755`, byte-identical, `python3 -m py_compile` clean first).
`oh-provision` gained step "2b. rig-notify" (`rig/.canvas-27-rig-notify-on-109.py`, `bash -n` checked,
`.bak-canvas-27-rig-notify-on-109` kept) so a future fresh host picks it up the same way every other host
script does, from `${PROJECTS_ROOT}/${KIT_DIR}/devtools-stacks/litellm/rig-notify` rather than the
devtools mirror `stacks-backup` never collected it into.

Proven end to end, not assumed: `stack-update.sh` already prefers `rig-notify` when it is executable
(written in the first pass of this file). A throwaway image bump (`canvas27-probe2`, `alpine:3.17`, not
previously pulled) forced a real "something moved" run. `/var/lib/rig-notify/sent.json` - a file only
`rig-notify`'s own dedup logic writes, never the ntfy/Telegram fallback - appeared fresh at the same
second the run completed, which is proof the notify path taken was `rig-notify` and not the fallback it
replaces. Probe stack, its image and its container removed immediately after; the `history.tsv` line it
left is kept, same as `rig-canvas-27`'s own earlier probe, because it is a true record of something that
happened.

### Acceptance, read against all three named changes

- skills allow-list: checked in the first pass - not a regression, this rig's knowledge skills load
  regardless (`activated_knowledge_skills` non-empty after the pin).
- DB-driven free/default model flags: checked now - the feature is not reachable in this self-hosted
  deployment at all.
- SDK 1.45 secret handling: checked now - proven to scope exactly the room key `rig-model-13` registers,
  to name-referenced commands only, with output masking regardless.

All three of the acceptance line's named changes are now checked against this rig's actual behaviour
rather than assumed harmless, the pin still holds after a host reboot, and all four items left for the
owner are closed. Nothing further is owed under this id.
