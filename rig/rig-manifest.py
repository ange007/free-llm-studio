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
    ("rig.conf.example", "the install template: a clean rig copies it to /etc/rig.conf. Only the template travels - the live rig.conf carries one installation's addresses, keys and time zone"),
    ("rigconf.py", "how bash and python read them, environment first"),
    ("rig-stack-env", "write the stack .env files a fresh host has none of"),
    ("rig-root-sane", "is this really the shared tree, or an empty mount point pretending to be it"),
    ("rig-inventory", "one picture of the whole rig: containers, timers, orphaned scripts"),
    ("rig-inventory-local", "what one host runs, as JSON, identically on every host"),
    ("stack-update.sh", "pull and restart the stacks"),
    ("stacks-backup", "write the stacks back to the mirror"),
    ("env-backup", "version the .env files nothing else keeps a copy of"),
    ("mega-revert-watch", "catch a stale mirror sync silently reverting tracked files"),
    # shared-perms-guard is not here: it lives in devtools-stacks/app-host-scripts, which travels as a
    # whole directory by its own include row. Named here it looked under the wrong directory and the
    # build reported it MISSING while the very next include line copied it in - a false alarm in the
    # one log line that exists to name real missing files.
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
    # litellm-engine-watch (its unit and its tool) is not published: the 2026-12-01 release decision
    # keeps the engine watcher on the live rig only. Its files stay in this mirror - the mirror is the
    # live rig's, and the export carries what the manifest names.
    ("rig-dropins/model-watch-tell.conf", "the drop-in that makes core's model-watch call the rig's notifier - the seam between the two halves, in one file"),
    ("rig-dropins/last-chance-scrub.service.d/10-rig-onfailure.conf", "who is told when a core unit fails: the core unit names no hook, this rig adds one"),
    ("rig-dropins/litellm-memory-watch.service.d/10-rig-onfailure.conf", "who is told when a core unit fails: the core unit names no hook, this rig adds one"),
    ("rig-dropins/litellm-reload-recheck.service.d/10-rig-onfailure.conf", "who is told when a core unit fails: the core unit names no hook, this rig adds one"),
    ("rig-dropins/quota-replan.service.d/10-rig-onfailure.conf", "who is told when a core unit fails: the core unit names no hook, this rig adds one"),
    # the engine-watch drop-in goes with its unit: a drop-in for a unit the export does not carry
    # would install a hook for nothing, and read as a unit that was forgotten half-way.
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
    # litellm-engine-watch: see the unit list - the watcher stays on the live rig, the export keeps
    # the notifier it calls.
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
# these before the general anonymiser: a placeholder that is still syntactically valid in its own file is a
# substitution, while what the anonymiser does to the same line is a redaction.
#
# The live `rig.conf` is deliberately NOT in this table. It used to be: its rows rewrote one
# installation's addresses into neutral defaults, which put a second, half-redacted copy of the install
# config in every export and left the Core's helpers behind. What travels is the template
# (`rig.conf.example`), and a public rig gets `envfile.py`/`filestore.py` with the Core artifact.
DEFAULTS = [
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
    # ---- the installation's own projects in a functional position (owner, 2026-11-30) ----
    #
    # `rig/export-privacy.py` neutralises a private name by rewriting it to a neutral example, which is
    # the right answer for prose and the wrong one here: a project map, a sandbox volume and a default
    # list renamed to an example reads as working and is not, and a reader's own projects belong in a
    # setting rather than in a literal. So the functional positions become a setting or a commented
    # example *here* - before the anonymiser runs, so the neutral never has to be rewritten back.
    #
    # The default list: the guard sweeps the projects the setting names, and nothing else until it does.
    ("devtools-stacks/app-host-scripts/project-dir-perms-guard", r"(?m)^DEFAULT_PROJECTS = \(.*\)$",
     'DEFAULT_PROJECTS = tuple(p for p in rigconf.get("PROJECT_DIR_PERMS_PROJECTS", "")'
     '.replace(",", " ").split())',
     "the six are this installation's own project list; a reader's is a setting with a neutral empty "
     "default, and the config file beside the script stays the documented door"),
    # ...and the docstring that explained the old fallback, so the published copy is not left describing
    # a default that no longer exists.
    ("devtools-stacks/app-host-scripts/project-dir-perms-guard",
     r"the default is this rig's own six, under this\n    rig's own projects root - so an installation "
     r"that has not written the config yet still sweeps\n    exactly what 2026-09-28's incident measured\.",
     "the default is whatever\n    `PROJECT_DIR_PERMS_PROJECTS` names (nothing until it does); the "
     "config file is\n    the documented door, one full project path per line.",
     "the sentence described this rig's own six; the published copy describes its own setting"),
    # The project map: a published copy carries the map commented as an example, in the very format its
    # own header documents (`<tree, relative to the projects root>  <mirror name>`), and `@carry` - the
    # rig's own refs, not this installation's projects - stays live for whichever reader fills a row.
    ("devtools-stacks/app-host-scripts/mirror-sync.conf",
     r"(?m)^([a-z0-9][A-Za-z0-9@._-]*(?:/[A-Za-z0-9@._-]+)?)[ \t]+([A-Za-z0-9@._-]+)$",
     r"# \g<1>  \g<2>",
     "the map is this installation's own project list; a reader writes their own rows, and the format "
     "the header documents is preserved by the example rows that stay"),
    # The sandbox volume set: one example project plus the shared conventions, every mount the canvas
    # state needs unchanged. `[^\n\\]*` and not `[^\\]*`: a character class that stops at a newline
    # cannot swallow the next physical line if a future edit folds the line's continuation away.
    ("devtools-stacks/systemd/openhands-serve.service", r"-e SANDBOX_VOLUMES=[^\n\\]*",
     "-e SANDBOX_VOLUMES=${PROJECTS_ROOT}/example-app:/workspace/example-app:rw,"
     "${PROJECTS_ROOT}/libs:/workspace/libs:rw,${PROJECTS_ROOT}/components:/workspace/components:rw,"
     "/root/oh-workspace/conversations:/oh-state/conversations:rw,"
     "/root/oh-workspace/bash_events:/oh-state/bash_events:rw,"
     "/root/.openhands-sandbox-home:/home/openhands/.openhands:rw,"
     "/root/.openhands/skills:/home/openhands/.openhands/skills:ro,"
     "/root/oh-workspace/no-git:/workspace/.git:ro,/root/shadow-git:/shadow-git:ro",
     "the sandbox bound this installation's own project tree by name; a reader's rig binds its own, and "
     "the two shared monorepo directories travel as the general conventions they are"),
    # ...and the setting `${PROJECTS_ROOT}` is read from: systemd expands only what the unit's own
    # EnvironmentFile lines give it, and this unit's single one names a transient address file - so an
    # unset variable would quietly bind a root-relative path, which is exactly the shape of a file
    # that reads as working and is not. The sibling units all read `/etc/rig.conf`; this one joins them,
    # with `-` on the line so a host that has not written the file yet still starts.
    ("devtools-stacks/systemd/openhands-serve.service",
     r"(?m)^EnvironmentFile=-/run/openhands-serve\.env$",
     "EnvironmentFile=-/run/openhands-serve.env\nEnvironmentFile=-/etc/rig.conf",
     "the volume default above reads ${PROJECTS_ROOT}, which is a config value only systemd reads from "
     "the unit's own EnvironmentFile lines: the sibling units all read /etc/rig.conf, and this one must "
     "too or it binds a path nobody writes"),
    # The projects-root defaults (2026-10-25 root rename): the anonymiser turns a path literal into
    # `${PROJECTS_ROOT}`, which is not a default - it is a file that reads as working and is not. A
    # neutral path-shaped default is. `rigconf.py`'s twin block, same rows, so the pair the
    # `test_projects_root_one_place.py` invariant holds equal in the source stays equal in the export.
    ("devtools-stacks/rig-core/rigcore/common/config.py", r'(?m)^PROJECTS_ROOT_DEFAULT = "[^"]*"$',
     'PROJECTS_ROOT_DEFAULT = "/srv/projects"',
     "this host's view is `/etc/rig.conf`'s answer; the default a stranger inherits is a neutral one"),
    ("devtools-stacks/rig-core/rigcore/common/config.py",
     r'(?m)^APP_HOST_PROJECTS_ROOT_DEFAULT = "[^"]*"$',
     'APP_HOST_PROJECTS_ROOT_DEFAULT = "/srv/projects"',
     "the app host's spelling is this rig's own; the published default is neutral"),
    ("devtools-stacks/rig-core/rigcore/common/config.py", r"(?m)^ROOT_ALIASES = \(.*\)$",
     'ROOT_ALIASES = ("/srv/projects",)',
     "the alias list is every spelling this rig's tree had during the move; a published registration "
     "starts from the neutral one"),
    # The twin block's two assignment lines carry trailing comments (the config.py ones do not), and the
    # comments are this rig's own answer, not a description of the setting - "this host's view today",
    # "the path worktree add records there". So the match takes the whole line, or the published copy
    # would read a neutral default explained as this installation's live path.
    ("devtools-stacks/host-scripts/rigconf.py", r'(?m)^PROJECTS_ROOT_DEFAULT = "[^"]*".*$',
     'PROJECTS_ROOT_DEFAULT = "/srv/projects"  # a host writes its own view in /etc/rig.conf '
     '(PROJECTS_ROOT)',
     "the twin of the config.py row above: the two blocks hold the same defaults, and the sentence that "
     "described this host's live view is replaced by the documented door"),
    ("devtools-stacks/host-scripts/rigconf.py",
     r'(?m)^APP_HOST_PROJECTS_ROOT_DEFAULT = "[^"]*".*$',
     'APP_HOST_PROJECTS_ROOT_DEFAULT = "/srv/projects"  # a host writes its own in /etc/rig.conf '
     '(APP_HOST_PROJECTS_ROOT)',
     "the twin of the config.py row above, and the comment included: it named this rig's own path as if "
     "it were a reader's"),
    ("devtools-stacks/host-scripts/rigconf.py", r"(?m)^ROOT_ALIASES = \(.*\)$",
     'ROOT_ALIASES = ("/srv/projects",)',
     "the twin of the config.py row above"),
    # The hooks file's default is this operator's own workspace path; a published host writes its own.
    ("devtools-stacks/rig-core/rigcore/common/config.py",
     r'_setting\("HOOKS_PATH", "/hooks.json" if _IN_CONTAINER else "[^"]*"\)',
     '_setting("HOOKS_PATH", "/hooks.json" if _IN_CONTAINER else "/var/lib/rig/hooks.json")',
     "the host-side default named this operator's own tree; a reader installs its own path, and the "
     "container-side default is already the generic one"),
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
