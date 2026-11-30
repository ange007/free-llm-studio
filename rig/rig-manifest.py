# -*- coding: utf-8 -*-
"""Name what the *optional integration* half is, so `rig/make-rig.sh` can build it.

The owner's decision of 2026-09-14 (`docs/TASKS/rig-split-69-...`): the integration half - canvas, the
Telegram bridge, the room/task/dispatch/review machinery - is published as a **generated clean export** of
this private repository, with no inherited history. This repository stays private and keeps everything.

So this is the rig-side twin of `core-manifest.py`, and it obeys the same rule for the same reason:

    a file travels because it is named, not because nobody remembered to exclude it.

`make-public.sh` was the other way round - rsync the whole rig, subtract an EXCLUDE list, hope. That is how
`install.ps1` once shipped with this gateway's address inside it: nobody had remembered `.ps1`. An exclude
list fails silently every time the tree grows; a manifest fails loudly, by leaving a new file behind.

Two judgement calls are made here rather than in the build script, because they are decisions and not
mechanics:

**The panel does not travel.** `review-server` and `devtools-stacks/review-panel/` straddle the line - the
panel does gateway configuration (providers, models, queues, settings) *and* room/canvas orchestration
(dispatch, Rooms, tasks, diffs, review) in one process - and the obvious reading is that the room half
belongs here. The owner chose otherwise in `rig-panel-70`: **one panel exists, it ships with core, and its
room-facing half is gated at runtime** - dormant when no integration is configured, lit up when one is. So
the integration export ships no panel code at all. Anything here that exists only to serve the panel goes
with it: `provider-request-carry` carries a panel request to the gateway and the answer back, and without
the panel there is nothing on either end of it.

This is the decision most likely to be re-litigated, so the reason is worth keeping: a second copy of the
panel in a second repository is a second copy that drifts. `rig-repo-05` spent its whole history on
exactly that failure, and a runtime gate has no copy to drift.

**A file whose substance is *this* workspace does not travel at all.** Three of them (`01-workspace.md`,
`project-selection`, `cross-project-work`) and the canvas workspace's `AGENTS.md` are inventories of this
installation's own projects. Anonymising them would produce a plausible-looking document about a workspace
that does not exist, which is worse than omitting them. What travels instead is the *renderer*:
`oh-workspace-skill`, `oh-workspace-scan.py` and the template they render from.

Writes `docs/rig/manifest.json`, which `rig/make-rig.sh` builds from. The manifest itself is deliberately
**not** in the export: it names what stayed behind, and the list of what stayed behind is this
installation's own inventory.

    python3 rig/rig-manifest.py [root]
"""
import fnmatch
import io
import json
import os
import sys

ROOT = sys.argv[1] if len(sys.argv) > 1 else "."

# Directories and single files, each with the reason it is part of the optional integration half.
INCLUDE = [
    # -- the agent and the things it talks through
    ("devtools-stacks/agent-canvas", "the canvas itself: the compose that runs the agent server"),
    ("devtools-stacks/studio-bridge", "the bridge: one Telegram topic is one conversation, the progress card, the buttons, the goal watcher"),
    ("devtools-stacks/serverkit-mcp", "the whitelisted-verb channel to the application host - the boundary that means the agent never gets a shell there"),
    ("devtools-stacks/conversation-mcp", "the agent's own conversation tools"),
    ("devtools-stacks/websearch-mcp", "search, as an MCP server rather than a scraped page"),
    ("devtools-stacks/playwright-mcp", "a browser the agent can drive"),
    ("devtools-stacks/searxng", "the search back end websearch-mcp queries"),
    ("devtools-stacks/ntfy", "push, so a watcher can tell somebody without a bot token"),
    ("devtools-stacks/proxy", "traefik: how a room's application gets a name and a route"),

    # -- the behaviour layer
    ("devtools-stacks/oh-subagents", "the sub-agent definitions: they inherit neither the suffix nor the parent's skills, so each carries its own rules"),
    ("devtools-stacks/etc-openhands", "the app-server settings with no environment variable of their own, and the canonical system-message suffix"),
    ("devtools-stacks/oh-skills", "the workspace skill's template - the renderer's input, not a rendered skill"),
    ("devtools-stacks/canvas-workspace", "the workspace hooks: the git-write guard, the read de-duplicator, the image tool, the model bench"),

    # -- the application host's half of the channel
    ("devtools-stacks/app-host-scripts", "what runs behind the forced command on the application host: sk-run's verbs, worktrees, memory limits, routes, the permissions guard"),

    # -- the rig's own machinery
    ("devtools-stacks/rig-core", "the rigcore package: studio-bridge imports it unconditionally, the task store's one code path lives inside it, and the idempotent installer that lays it on a host (a missing package measured as `skipped: no devtools-stacks/rig-core/rigcore` in oh-provision step 5e, and a crash-looping bridge)"),

    # -- documents
    ("SETUP-NEW-RIG.md", "the runbook: what to register, install and configure, in order"),
    ("SETUP-NEW-RIG.uk.md", "the same runbook, Ukrainian - a translation of a public document, not private content"),
    ("agent-rules.md", "the behaviour layer written down: where each rule lives and the verbatim prompt text"),
    ("bootstrap.sh", "from a mounted mirror to a working `oh-provision` - the gap between step 3 and step 4"),
    ("docs/PRESENTATION.md", "what this is, for somebody who has not read the runbook"),
    ("devtools-stacks/README.md", "what each stack in that directory is"),
    ("LICENSE", "the licence"),
    ("CONTRIBUTING.md", "how to contribute"),
    ("CODE_OF_CONDUCT.md", "the code of conduct"),
    ("SECURITY.md", "how to report something"),
    (".github", "the two checks worth running on a pull request: key shapes, and files that must never be committed"),
    (".gitignore", "so a clone does not immediately look dirty"),
]

# Named file-by-file inside an included directory, because their substance is this installation's own
# workspace rather than the machinery that serves any workspace.
EXCLUDE_PATHS = [
    ("devtools-stacks/canvas-workspace/AGENTS.md",
     "an inventory of this rig's own projects and their shared packages; the renderer travels, the rendering does not"),
]

# The skills, one by one. The directory holds both kinds and they look identical from outside: a generic
# method skill and a rendered description of this workspace are both a SKILL.md.
SKILLS = [
    ("00-defaults.md", "the always-on defaults"),
    ("automations-here", "how an automation is added to this kind of rig"),
    ("caveman", "compressed answers"),
    ("caveman-commit", "compressed commit messages"),
    ("caveman-help", "the caveman reference card"),
    ("caveman-review", "compressed review comments"),
    ("compress", "compressing a memory file, with its scripts"),
    ("language-consistency", "answer in the language of the request - the neutral rule, after rig-i18n-28 removed the baked one"),
    ("model-tiering", "which lane a piece of work belongs in"),
    ("ponytail", "the debt/gain review method"),
    ("ponytail-audit", "its audit pass"),
    ("ponytail-debt", "its debt pass"),
    ("ponytail-gain", "its gain pass"),
    ("ponytail-help", "its reference card"),
    ("ponytail-review", "its review pass"),
    ("safe-code-changes", "how to change code without breaking what already runs"),
    ("self-infrastructure", "the agent may reconfigure its own host - with the topology table `oh-topology-skill` re-renders on each rig"),
    ("serverkit-testing", "how tests are run through the whitelisted channel, and why dev servers stay asleep"),
    ("side-calls", "when to spend a side call on a bigger model"),
    ("tool-habits", "the tool habits measured to be worth having"),
    ("ws-grounding", "ground a claim in a run, not a recollection"),
    ("ws-output", "what an answer has to contain"),
    ("ws-plans", "how a plan is written and kept honest"),
    ("ws-search", "how to search a large tree without burning a minute"),
    ("ws-sites", "read the page, not only the code"),
    ("ws-steps", "how a step is sized"),
    ("ws-tests", "before and after, with the command"),
    ("ws-worktree", "one room, one worktree"),
]

# Skills deliberately left behind, with the reason - a reader will notice they are missing.
SKILLS_LEFT = [
    ("01-workspace.md", "a *rendered* artefact of this workspace; `oh-workspace-skill` regenerates it from the template that does travel"),
    ("project-selection", "a list of this installation's seventeen projects"),
    ("cross-project-work", "about this installation's two applications and the five packages they share"),
]

# The host scripts, one by one. This directory is mixed by role: core takes `model-watch` out of it and
# everything else here is the integration half. Named individually anyway, because this is the directory
# where a mistake publishes an address.
HOST_SCRIPTS = [
    # canvas
    ("canvas-apply", "make the live canvas match canvas.json: one diff (--check) or one apply"),
    ("canvas-agent-profiles", "per-topic tool sets for the canvas GUI"),
    ("canvas-lane-follow", "point the canvas at whatever gateway lane is actually working"),
    ("canvas-llm-profiles", "one LLM profile per gateway lane, so a fresh rig can open a room"),
    ("canvas-mcp-servers", "register the MCP servers an agent profile refers to"),
    ("canvas-watch", "restart the canvas only when idleness is proven from disk"),
    ("canvas-workspace-guard", "recreate the canvas when its /workspace is bound to another filesystem than the project tree"),
    # the agent server's configuration
    ("oh-apply-config", "bring the whole OpenHands configuration to its intended state, idempotently"),
    ("oh-hooks-apply", "put the pre-tool guard where the canvas looks for it"),
    ("oh-provision", "deploy every stack from the mirror onto a fresh devtools host - dry run by default"),
    ("oh-skills-lint", "catch front-matter that makes the loader drop skills silently"),
    ("oh-skills-snapshot-patch.py", "refresh the account-level skills snapshot"),
    ("oh-suffix-patch.py", "push the canonical suffix to both backends, with the language clause filled from /etc/rig.conf"),
    ("oh-topology-skill", "fill *this* host's own address into the self-infrastructure skill, at apply time"),
    ("oh-verify-infra", "read-only check of the parts of the loop outside OpenHands itself"),
    ("oh-workspace-scan.py", "describe the projects in the workspace, from the files themselves"),
    ("oh-workspace-skill", "render the always-on workspace skill from the actual workspace"),
    ("rig_origin.py", "makes git's own state agree with the canvas's vendored worktree-start-point "
     "resolver before a dispatch begins, so a freshly dispatched room does not start from a stale "
     "origin/HEAD (rig-canvas-71). Imported by review-server's dispatch_task() inside a try/except that "
     "already degrades to a skipped check when the module is absent - the same runtime gate rig-panel-70 "
     "uses for the rest of the room-facing half, so core's own copy of review-server needs nothing added "
     "to ship without it"),
    # rooms and tasks
    ("room-outcome-audit", "a room that says finished and left its task file untouched did not finish anything"),
    ("room_keys.py", "a room's own gateway key: minted at dispatch, revoked when the room is gone"),
    ("rig-taskstore", "the operator's door to the task store (`refs/rig/tasks` of a project's repository): build, fill and read the store, cut a project over and take it back"),
    ("project-brief", "the questions a project can only answer by being read, and whether the answers have aged"),
    ("project-map", "describe any project from its files, on detectors rather than one framework's shape"),
    ("shared-map-gen", "the shared-dependency map, from what the projects declare"),
    # this rig, and the next one
    ("rig-ops-mcp", "mint and check the bearer of the rig-ops HTTP route on the panel host; the one secret the route asks for"),
    ("rig.conf", "the few facts that differ between rigs - shipped with neutral defaults, see `defaults` below"),
    ("rig.conf.example", "the public template a clean rig copies to /etc/rig.conf; the live rig.conf travels with the same rows, its per-installation values rewritten by the defaults below"),
    ("rigconf.py", "how bash and python read them, environment first"),
    ("envfile.py", "the one reader and writer of every KEY=value file (.env, rig.conf): one quote rule, mode before content"),
    ("rig-stack-env", "write the stack .env files a fresh host has none of"),
    ("rig-root-sane", "is this really the shared tree, or an empty mount point pretending to be it"),
    ("rig-inventory", "one picture of the whole rig: containers, timers, orphaned scripts"),
    ("rig-inventory-local", "what one host runs, as JSON, identically on every host"),
    ("stack-update.sh", "pull and restart the stacks"),
    ("stacks-backup", "write the stacks back to the mirror"),
    ("env-backup", "version the .env files nothing else keeps a copy of"),
    ("mega-revert-watch", "catch a stale mirror sync silently reverting tracked files"),
    ("shared-perms-guard", "keep the shared tree readable by the application containers"),
    ("site-watch", "notice when a project site stops answering"),
    ("site-watch.conf.example", "and what to point it at"),
    ("litellm-usage-push", "carry the gateway's usage snapshot to the mirror the dashboard reads"),
    ("model-watch-notify", "the rig's half of model-watch: core measures and writes, this decides who to tell"),
    ("rig-host-memory", "the hypervisor's host / per-guest / iGPU GTT memory, pushed to the gateway for rig-health - GTT is RAM no guest's limit counts"),
    ("rig-vhost-nfs-guard", "the hypervisor's watch for the vhost/NFS reclaim deadlock (22.09), now with GTT beside per-guest memory in every alert"),
    # the snapshot safety net under an agent that edits files
    ("shadow-snap", "snapshot every synced project into a git repo outside it - the project's own repo is never touched"),
    ("shadow-mirror", "push those snapshots to the share so the mirror can carry them offsite"),
    ("shadow-status", "what has been snapshotted, and when"),
    ("shadow-log", "the snapshots of one project"),
    ("shadow-diff", "the working tree against a snapshot"),
    ("shadow-resolve", "git-dir and work-tree for a project name"),
    ("shadow-restore", "bring files back from a snapshot, without dirtying git status"),
]

# The units, one by one, for the same reason `core-manifest.py` names its own: that directory holds 71
# files and most of them belong to the other half.
UNITS = [
    ("rig-ops-mcp.service", "the rig-ops MCP server's own http route, on the panel host"),
    ("canvas-lane-follow.service", "follow the working lane"),
    ("canvas-lane-follow.timer", "and keep following it"),
    ("canvas-watch.service", "the canvas watchdog"),
    ("canvas-watch.timer", "on a schedule"),
    ("canvas-workspace-guard.service", "the canvas bound to the real project tree"),
    ("canvas-workspace-guard.timer", "on a schedule"),
    ("openhands-serve.service", "the agent server itself"),
    ("room-outcome-audit.service", "rooms that finished nothing"),
    ("room-outcome-audit.timer", "on a schedule"),
    ("shared-map.service", "the shared-dependency map"),
    ("shared-map.timer", "daily"),
    ("shared-perms-guard.service", "the shared tree's permissions"),
    ("shared-perms-guard.timer", "on a schedule"),
    ("shadow-snap.service", "the snapshots"),
    ("shadow-snap.timer", "on a schedule"),
    ("shadow-mirror.service", "and their offsite copy"),
    ("shadow-mirror.timer", "on a schedule"),
    ("site-watch.service", "project sites"),
    ("site-watch.timer", "on a schedule"),
    ("stack-update.service", "stack updates"),
    ("stack-update.timer", "on a schedule"),
    ("stacks-backup.service", "the mirror of the stacks"),
    ("stacks-backup.timer", "on a schedule"),
    ("env-backup.service", "the .env versions"),
    ("env-backup.timer", "on a schedule"),
    ("mega-revert-watch.service", "the stale-sync watch"),
    ("mega-revert-watch.timer", "on a schedule"),
    ("litellm-usage-push.service", "usage to the dashboard"),
    ("litellm-usage-push.timer", "on a schedule"),
    ("model-watch-notify.service", "who to tell about what core measured"),
    ("model-watch-notify.timer", "on a schedule"),
    ("rig-host-memory.service", "the hypervisor's memory snapshot into the gateway"),
    ("rig-host-memory.timer", "every 10 minutes"),
    ("litellm-engine-watch.service", "photograph pg_stat_activity and the proxy's requests while the Prisma engine grows - it tells a human, so it is the rig's"),
    ("rig-dropins/model-watch-tell.conf", "the drop-in that makes core's model-watch call the rig's notifier - the seam between the two halves, in one file"),
    ("rig-dropins/last-chance-scrub.service.d/10-rig-onfailure.conf", "who is told when a core unit fails: the core unit names no hook, this rig adds one"),
    ("rig-dropins/litellm-memory-watch.service.d/10-rig-onfailure.conf", "who is told when a core unit fails: the core unit names no hook, this rig adds one"),
    ("rig-dropins/litellm-reload-recheck.service.d/10-rig-onfailure.conf", "who is told when a core unit fails: the core unit names no hook, this rig adds one"),
    ("rig-dropins/quota-replan.service.d/10-rig-onfailure.conf", "who is told when a core unit fails: the core unit names no hook, this rig adds one"),
    ("rig-dropins/litellm-engine-watch.service.d/10-rig-onfailure.conf", "who is told when a core unit fails: the core unit names no hook, this rig adds one"),
    ("rig-dropins/litellm-snapshot.service.d/20-git-store-repair.conf", "the gateway's config store goes back to its last whole commit after a crash, before the core's snapshot writes it"),
]

# `devtools-stacks/litellm` is the gateway host's `bin` directory as `stacks-backup` mirrors it, so a few
# tools that are not the gateway's live in it by accident of where they run. Core's manifest claims the
# whole directory; these are named here because the contract (`docs/contract.md` §5) puts them on the
# consumer's side of the seam, not the core's. Named one by one - taking the directory is what put them on
# the wrong side in the first place.
LITELLM_TOOLS = [
    ("rig-notify", "the notifier. §5: 'the core does not notify - sending that to Telegram, ntfy, Discord or a log is the consumer's job'. It reads a bot token; a gateway has no business holding one"),
    ("rig-run", "the forced command the rig-check key is allowed to run on the gateway host - this rig's own channel onto that machine, the twin of `sk-run` on the application host. §5: the core 'does not reach out of its host', and this is what reaches in"),
    ("rig-unit-failed", "what the OnFailure notice says - the unit's Result (oom-kill named), a count, keys redacted. Half of the notifier"),
    ("rig-notify@.service", "the gateway's OnFailure template that calls it"),
    ("litellm-engine-watch", "the Prisma-engine growth catcher; it calls rig-notify, which core does not carry"),
    ("oh-model-audit", "what each provider offers today against last time, and whether our config still holds - a decision about this rig's routing, not a gateway function"),
]

# Named here rather than taken, because each is a real question and a wrong answer is a published
# duplicate. Reported, not resolved: see the `unresolved` block this script prints.
LITELLM_LEFT = [
    ("rig-health, chain-audit", "they audit the gateway's own policy - duplicate routes, unmeasured links, a paid model leading a free tier. That is core's subject even though the name says rig"),
    ("oh-model-bench", "two divergent copies of this file exist in the tree, here and under `canvas-workspace`. The canvas copy travels because the canvas is what runs it; this one is left for the divergence to be resolved first"),
    ("llm-agent", "zero bytes in the mirror. Nothing to travel, and the same truncation class `make-core.sh`'s empty-file guard was written for"),
]

# Per-installation values that must ship as a default rather than as this rig's answer. The build applies
# these before the general anonymiser, because `PROJECTS_ROOT=${PROJECTS_ROOT}` is not a default, it is a
# broken file.
DEFAULTS = [
    ("devtools-stacks/host-scripts/rig.conf", r"^PROJECTS_ROOT=.*$", "PROJECTS_ROOT=/srv/projects",
     "this rig's projects live on an NFS mount; a reader's do not"),
    ("devtools-stacks/host-scripts/rig.conf", r"^KIT_DIR=.*$", "KIT_DIR=free-llm-studio",
     "the directory name is the same for anybody who clones this, so it stays"),
    ("devtools-stacks/host-scripts/rig.conf", r"^DEFAULT_LANG=.*$", "DEFAULT_LANG=",
     "empty is what a fresh rig should get: mirror the user's language and add nothing (rig-i18n-28)"),
    # The proxy's router rules name this network's second DNS zone, and the pihole row of the
    # self-infrastructure skill names its two dev-domain names. Neither is a secret, but neither is a
    # reader's either: `rig-host-29` measured a fresh rig inheriting exactly these, so the export gives them
    # a public placeholder instead. `.example.local` stays a syntactically valid traefik `Host()` rule, and
    # `*.now` stays a syntactically valid zone row - the anonymiser cannot do this, because a
    # `datetime.now()` call must survive unrewritten.
    ("devtools-stacks/proxy/dynamic.yml", r"Host\(`([a-z0-9\-]+)\.home\.local`\)",
     r"Host(`\g<1>.example.local`)", "the second zone is this installation's own; a reader's is not"),
    ("devtools-stacks/openhands-canvas/skills/self-infrastructure/SKILL.md", r"`kontrl\.now`, `vicus\.now`",
     r"`*.now`", "the two app names were this rig's dev domains; a reader's rig has its own"),
]

# What must never travel, with the reason. Everything not named above is excluded by default; these are
# the ones a reader might expect to find and should be told about.
EXCLUDE_NOTES = [
    ("keys.md, .env, devtools-stacks/studio-bridge/data/",
     "secrets, and the chat and room ids the bridge has learned"),
    ("log.md, docs/setup.md, docs/SESSION-*.md, docs/README-internal-*.md",
     "this installation's operational history - the whole reason the private repository stays private"),
    ("docs/TASKS/", "the task pipeline: what broke here, who was told, which room did it"),
    ("measurements/, plans/, model-audit.md, model-bench-*.txt, shared-map.md, inventory-*.json",
     "our numbers, our intentions, and generated inventories of this network"),
    ("rig/", "this installation's own patch history: one-off scripts run against a live host. They talk "
     "fluently about the policy, which is exactly what makes them look publishable and why they are named "
     "here rather than left to a filter"),
    ("attic/, claude-commands/, .claude/",
     "how this rig is driven and the debris of driving it"),
    ("devtools-stacks/litellm, quickstart, install.sh, install.ps1, SETUP-CORE.md, SETUP-PC.md, "
     "docs/models/, docs/contract.md, docs/providers-registry.json, docs/core",
     "the core half: published separately, as `free-llm`, with its own real history. Three tools are "
     "taken out of `litellm` individually - see `litellm_tools`"),
    ("devtools-stacks/host-scripts/review-server, devtools-stacks/review-panel/, "
     "devtools-stacks/systemd/review-server.service, devtools-stacks/host-scripts/provider-request-carry, "
     "devtools-stacks/host-scripts/dash-page.html",
     "the panel, and what exists only to serve it. `rig-panel-70`: one panel, shipped with core, its "
     "room-facing half gated at runtime rather than copied into a second repository"),
    ("devtools-stacks/app-stacks/", "the compose files of this installation's two applications"),
    ("devtools-stacks/openhands/",
     "the legacy backend's copy of the skills and sub-agents. Byte-identical to the canvas copy except for "
     "`language-consistency`, where it is the *older* text - shipping both would publish a fixed file and "
     "its unfixed twin side by side"),
    ("*/ROLLBACK-*.md", "this installation's own incident records"),
    ("devtools-stacks/sync/",
     "the sync unit registry and the global ignore list: this installation's unit names, its third-party "
     "storage pairs and its paths. The rigcore code reads a rig's registry from its own panel wherever "
     "it runs, and `rig-core/install` stages these files in only when it finds them, so the decision is "
     "that they stay with the installation that made them"),
    ("README.md, README.uk.md, docs/README-core.md",
     "written about this repository as a private mirror; the export opens with README-public.draft.md"),
    ("TROUBLESHOOTING.md",
     "core's manifest already takes it. It is one document about both halves, so a copy here would be a "
     "second copy to drift - but roughly half of what it covers is integration failure, so core is "
     "publishing an answer to questions its own readers cannot ask. Left as core's, and reported"),
]

# Files every repository needs a copy of. They are "claimed by both halves" and that is correct: a licence
# is not content that can drift, and a repository without one is not publishable.
SHARED_BY_DESIGN = {"LICENSE", "CONTRIBUTING.md", "CODE_OF_CONDUCT.md", "SECURITY.md", ".github",
                    ".gitignore"}

# Path patterns this manifest has already decided about, so the "nobody decided" check below reports only
# what is genuinely undecided. Written as patterns rather than derived from the prose notes above on
# purpose: a note is for a reader, this is for the check, and a pattern that stops matching is a signal.
DELIBERATE = [
    "devtools-stacks/app-stacks/*",
    "devtools-stacks/openhands/*",
    "devtools-stacks/litellm/*",
    "devtools-stacks/review-panel/*",
    "devtools-stacks/host-scripts/review-server",
    "devtools-stacks/host-scripts/dash-page.html",
    "devtools-stacks/host-scripts/provider-request-carry",
    "devtools-stacks/systemd/review-server.service",
    "devtools-stacks/inventory-*.json",
    "devtools-stacks/studio-bridge/data/*",
    "devtools-stacks/canvas-workspace/AGENTS.md",
    "devtools-stacks/openhands-canvas/skills/01-workspace.md",
    "devtools-stacks/openhands-canvas/skills/project-selection/*",
    "devtools-stacks/openhands-canvas/skills/cross-project-work/*",
    "*/ROLLBACK-*.md",
    # Gateway-side units core's own manifest has not named yet. Not this manifest's to claim, and not an
    # orphan of the integration half: recorded so the gap is core's to close, visibly.
    "devtools-stacks/systemd/model-health.*",
    "devtools-stacks/systemd/ollama.service",
    "devtools-stacks/systemd/ollama-watchdog.*",
    "devtools-stacks/systemd/rig-health.*",
    # The sync unit registry and the global ignore list: this installation's unit names, its third-party
    # storage pairs and its paths. `rig-core/install` stages `devtools-stacks/sync` into the release only
    # when it is present, and a new rig fills the same registry from its own panel, so the decision is
    # that it does not travel - recorded here so the "nobody decided" check stays quiet about something
    # that was, in fact, decided.
    "devtools-stacks/sync/*",
]

README = ("README-public.draft.md", "README.md")


def core_manifest(root):
    """What the other half already claims, so the two manifests can be checked against each other."""
    path = os.path.join(root, "docs", "core", "manifest.json")
    try:
        data = json.load(io.open(path, encoding="utf-8"))
    except (OSError, ValueError):
        return []
    paths = [entry["path"] for entry in data.get("include") or []]
    paths += ["devtools-stacks/systemd/" + unit["name"] for unit in data.get("units") or []]
    paths += ["devtools-stacks/host-scripts/" + tool["name"] for tool in data.get("host_scripts") or []]
    return paths


def covered(path, includes):
    return any(path == entry or path.startswith(entry.rstrip("/") + "/") for entry in includes)


includes = [entry for entry, _ in INCLUDE]
includes += ["devtools-stacks/openhands-canvas/skills/" + name for name, _ in SKILLS]
includes += ["devtools-stacks/host-scripts/" + name for name, _ in HOST_SCRIPTS]
includes += ["devtools-stacks/systemd/" + name for name, _ in UNITS]
includes += ["devtools-stacks/litellm/" + name for name, _ in LITELLM_TOOLS]

core = core_manifest(ROOT)
skipped_paths = [entry for entry, _ in EXCLUDE_PATHS]

# 1. Nothing may be claimed by both halves, except the handful of files every repository needs its own
#    copy of. A content file in two published repositories is a content file that will drift between them.
both = sorted(name for name in includes
              if covered(name, core) and name not in SHARED_BY_DESIGN)

# 2. Nothing under devtools-stacks may be claimed by neither half unless somebody decided so. That is the
#    check `make-public.sh`'s exclude list could not make: a directory added next month is *visibly*
#    unclaimed here, instead of quietly travelling because nobody remembered to exclude it.
orphans = []
stacks = os.path.join(ROOT, "devtools-stacks")
for here, dirs, files in os.walk(stacks):
    dirs[:] = sorted(d for d in dirs if d not in (".git", "__pycache__", "node_modules"))
    for name in sorted(files):
        rel = os.path.relpath(os.path.join(here, name), ROOT).replace(os.sep, "/")
        if covered(rel, includes) or covered(rel, core) or covered(rel, skipped_paths):
            continue
        if any(fnmatch.fnmatch(rel, pattern) for pattern in DELIBERATE):
            continue
        orphans.append(rel)

print("  manifest: %d entries (%d paths, %d skills, %d host-scripts, %d units, %d gateway-host tools)"
      % (len(includes), len(INCLUDE), len(SKILLS), len(HOST_SCRIPTS), len(UNITS), len(LITELLM_TOOLS)))
print("  claimed by core as well: %d  <- each of these is a file two published repositories would carry"
      % len(both))
for name in both:
    print("     %s" % name)
print("  under devtools-stacks and decided by nobody: %d" % len(orphans))
for name in orphans[:25]:
    print("     %s" % name)
if len(orphans) > 25:
    print("     ... and %d more" % (len(orphans) - 25))

manifest = {
    "version": 1,
    "half": "integration",
    "include": [{"path": path, "why": why} for path, why in INCLUDE],
    "exclude_paths": [{"path": path, "why": why} for path, why in EXCLUDE_PATHS],
    "skills": [{"name": name, "why": why} for name, why in SKILLS],
    "skills_left_behind": [{"name": name, "why": why} for name, why in SKILLS_LEFT],
    "host_scripts": [{"name": name, "why": why} for name, why in HOST_SCRIPTS],
    "units": [{"name": name, "why": why} for name, why in UNITS],
    "litellm_tools": [{"name": name, "why": why} for name, why in LITELLM_TOOLS],
    "litellm_left_behind": [{"what": what, "why": why} for what, why in LITELLM_LEFT],
    "defaults": [{"path": path, "match": match, "replace": replace, "why": why}
                 for path, match, replace, why in DEFAULTS],
    "readme": {"from": README[0], "to": README[1]},
    "exclude_notes": [{"what": what, "why": why} for what, why in EXCLUDE_NOTES],
    "unresolved": {"claimed_by_both": both, "claimed_by_neither": orphans},
}
out = os.path.join(ROOT, "docs", "rig", "manifest.json")
os.makedirs(os.path.dirname(out), exist_ok=True)
io.open(out, "w", encoding="utf-8", newline="\n").write(json.dumps(manifest, ensure_ascii=False, indent=1))
print("  written: docs/rig/manifest.json")
