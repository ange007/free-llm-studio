"""`rigcore.common.config` - every `os.environ` constant bridge.py reads at module level (design
section 3.3's first row), plus `rig_host_address`/`rig_url` (moved here rather than to
`common/__init__.py` as the design's appendix first grouped them: `REVIEW_URL`/`SK_MCP_URL` below
call `rig_url()` at module level, and `common/__init__.py`'s `wake_watcher` needs `GOAL_WATCH` from
here - the other way around is an import cycle, caught live by `python3 -c "import rigcore.common"`
raising `AttributeError` on the first attempt at this move; see this step's commit body).

135 of bridge.py's 137 measured env constants move here (two, both named `WATCH_DEBOUNCE`, are a
pre-existing duplicate top-level assignment in bridge.py itself - the second silently wins today;
left in bridge.py untouched, filed separately, not a decision this move makes)."""
import os
import re
import sys

import rigcore.common.budgets as _budgets
import rigcore.common.places as _places
import rigcore.common.waits as _waits


_RIGCONF_WARNED = []


def _rigconf_unreadable(exc):
    """/etc/rig.conf could not be read through `rigconf` (an import error, or a half-loaded import cycle): once, on stderr."""
    if not _RIGCONF_WARNED:
        _RIGCONF_WARNED.append(1)
        print("rigcore.common.config: /etc/rig.conf not read, using the environment and defaults: %s: %s"
              % (type(exc).__name__, exc), file=sys.stderr)


def _setting(name, default=None):
    """One configuration value, resolved the same way on every host: the environment, then `/etc/rig.conf` (through
    `rigconf`, the one reader of that file), then `default`. An empty environment value counts as unset.

    The bridge container has no `/etc/rig.conf` and no `rigconf`, so there the environment answers alone; on the
    host (rig-autodispatch, the panel, the watchdogs) the environment is whatever the unit file passes in, and the
    rig's own file answers for the rest. No name is special: every value below goes through here.
    """
    value = os.environ.get(name)
    if not value:
        for base in ("/usr/local/lib", "/usr/local/bin"):
            if base not in sys.path:
                sys.path.append(base)                              # appended: a checkout's own copy still wins
        try:
            import rigconf
            value = rigconf.get(name)
        except Exception as exc:                                   # noqa: BLE001 - the environment answers, but say so once
            if not (isinstance(exc, ModuleNotFoundError) and exc.name == "rigconf"):     # not installed: the bridge container
                _rigconf_unreadable(exc)
    return value if value or default is None else default


def rig_setting(name, default=None):
    """The public name of the resolver above: what every script and module asks for a rig setting, so that one
    precedence (environment, `/etc/rig.conf`, default) holds on every host and in every container."""
    return _setting(name, default)


def rig_setting_any(names, default=None):
    """The first of `names` that is set: every name in the environment first (a one-off run overrides anything), then every name in
    `/etc/rig.conf`, in the order given, then `default`. What a setting that used to have several names is read through: the one
    current name first, the old ones after it (a rig.conf or a unit written with an old name keeps working)."""
    for name in names:
        value = os.environ.get(name)
        if value:
            return value
    for name in names:
        value = _setting(name)
        if value:
            return value
    return default


# ---------------------------------------------------------------- where things are (audit 2026-10-22, F11)
#
# Every place the rig names that differs between rigs is read here, under ONE name with one default; a script or module that needs the place
# asks the function below and never carries the literal. (The hosts without rigcore - 104, 105, serv1 - read `rig.conf` through `rigconf` and
# have no code that needs these.) `tests/test_one_place_per_path_2026_10_22.py` fails when a literal of one of them appears again.
#
# The goal records (one `<cid>.goal.json` per room, and the stores beside them) lived under nine names, one per script that grew its own:
# `RIG_GOAL_DIR` is the name now, the others are read as aliases so a rig.conf or a unit written with one keeps working. The general names
# come before the specific ones; the order matters only when two disagree.
GOAL_DIR_NAME = "RIG_GOAL_DIR"
GOAL_DIR_ALIASES = ("RUN_SNAP_DIR", "SNAP_DIR", "AUTODISPATCH_GOAL_DIR", "ROOM_AUDIT_GOALS", "ROOM_FAILURES_GOALS", "RIG_STALE_HOLDS_GOAL_DIR")

# The bridge's stack: its directory under STACKS_ROOT, its compose service and its container are one name (`BRIDGE_STACK`). `rigconf` holds the same two
# defaults for a host script (tests/test_rig_rename_bridge_2026_10_26.py holds them equal); `rig/rig-rename-bridge repo --apply` rewrites the default in the
# window's commit. Every reader of the stack's name or directory asks the functions below and never carries the literal.
STACKS_ROOT = "/opt/stacks"
BRIDGE_STACK_DEFAULT = "studio-bridge"


def bridge_stack():
    """The bridge's stack name (`BRIDGE_STACK`): directory, compose service and container."""
    return rig_setting("BRIDGE_STACK", BRIDGE_STACK_DEFAULT)


def bridge_dir(*parts):
    """`/opt/stacks/<BRIDGE_STACK>[/parts...]` as a HOST sees it (inside the container the same files are `/data/...`)."""
    return os.path.join(STACKS_ROOT, bridge_stack(), *parts)


def host_goal_dir():
    """The bridge's `/data/run-snapshots`, as a host sees the bridge's data directory."""
    return bridge_dir("data", "run-snapshots")


def goal_dir(default=None):
    """The goal-records directory. `default`: where this process keeps it when nothing names it (the bridge: beside its state file; a host: the
    bridge's data directory as the host sees it, `host_goal_dir()`)."""
    return rig_setting_any((GOAL_DIR_NAME,) + GOAL_DIR_ALIASES, default or host_goal_dir())


# The projects root as THIS host sees it (`/mnt/mega` on the devtools host). `ROOM_AUDIT_PROJECTS`, the audit's own name for it, is its alias.
# The alias list and the three defaults are `rigconf`'s (the one reader on a host); the bridge container has no rigconf, so they are spelled
# here too and tests/test_projects_root_one_place.py holds the two blocks equal. The root rename (design 2026-10-25) changes rig.conf, not these.
ROOT_ALIASES = ("/opt/data/projects", "/opt/data/cloud/mega/Domains", "/mnt/mega")
PROJECTS_ROOT_DEFAULT = "/mnt/mega"
APP_HOST_PROJECTS_ROOT_DEFAULT = "/opt/data/cloud/mega/Domains"
CANVAS_ROOT_DEFAULT = "/workspace"
CANVAS_VIEWS = ("/projects",)
PROJECTS_ROOT_ALIASES = ("ROOM_AUDIT_PROJECTS",)


def projects_root():
    """The directory the projects live in, on this host (read at call time, so a test or a one-off run that names it is seen)."""
    return rig_setting_any(("PROJECTS_ROOT",) + PROJECTS_ROOT_ALIASES, PROJECTS_ROOT_DEFAULT).rstrip("/") or "/"


def app_host_projects_root():
    """The projects root as the app host spells it (`APP_HOST_PROJECTS_ROOT`, older names `SK_CANON`, `CANON_ROOT`): what `git worktree add`
    records there, and so the spelling of every room tree."""
    return rig_setting_any(("APP_HOST_PROJECTS_ROOT", "SK_CANON", "CANON_ROOT"), APP_HOST_PROJECTS_ROOT_DEFAULT).rstrip("/") or "/"


def view_roots():
    """Every spelling of the tree a path or a git registration may carry: the canvas's mounts, the app host's path, this host's, every alias."""
    out = []
    for root in (CANVAS_PROJECT_ROOT,) + CANVAS_VIEWS + (app_host_projects_root(), projects_root()) + ROOT_ALIASES:
        if root not in out:
            out.append(root)
    return tuple(out)


# ---------------------------------------------------------------- the base pin's enforcement (design 2026-11-27, project base branch and sync health)
#
# An explicit, host-owned opt-in for the panel dispatch's base pin gate (`rigcore.panel.dispatching`'s
# `_base_pin_check` / `_base_pin_preflight`). Off by default: a fresh rig, and every host that leaves the key
# unset, dispatches on the legacy base resolution exactly as before - even with a missing or corrupt settings
# store. Its value comes from the operator config only (the environment, then `/etc/rig.conf`, then the
# default) and is never read from, or inferred off, the settings store: a store that is missing or corrupt can
# neither switch the gate off on a host that opted in, nor switch it on. Read at call time, so a rig.conf edit
# (or a test) turns it on and off without a restart.
BASE_PIN_ENFORCE_NAME = "BASE_PIN_ENFORCE"
BASE_PIN_ENFORCE_ON = ("1", "on", "yes", "true")


def base_pin_enforce():
    """Whether dispatch enforces a project's pinned base before the first destructive step of a dispatch.
    Opt-in: unset, empty or any value other than 1/on/yes/true (case-insensitive) is off - the default.
    Read through the one reader above, at call time, from operator config only (never the settings store)."""
    return rig_setting(BASE_PIN_ENFORCE_NAME, "off").strip().lower() in BASE_PIN_ENFORCE_ON


def kit_dir():
    """The name of the rig's own repository directory under the projects root (`KIT_DIR`)."""
    return rig_setting("KIT_DIR", "free-llm-studio")


def kit_stacks(*parts):
    """`<projects root>/<KIT_DIR>/devtools-stacks[/parts...]` on this host: the repository's mirror, where the rig's own files (guard.json, usage.json,
    the router config, the canvas helper scripts) sit. Never spelled as a literal."""
    return os.path.join(projects_root(), kit_dir(), "devtools-stacks", *parts)


def litellm_mirror():
    """The directory that mirrors the gateway's files on this host (`LITELLM_MIRROR`, else the repository's `litellm/`): usage.json, guard.json,
    quality-index.json, the router config, room-model-usage.json."""
    return os.environ.get("LITELLM_MIRROR") or kit_stacks("litellm")


def canvas_project_path(project=""):
    """A project's directory as the canvas spells it: `<CANVAS_PROJECT_ROOT>/<project>` (the root itself for no project)."""
    project = str(project or "").strip("/")
    return "%s/%s" % (CANVAS_PROJECT_ROOT, project) if project else CANVAS_PROJECT_ROOT


def under_canvas_root(path):
    """True when `path` is the canvas's project root or lies under it."""
    text = str(path or "")
    return text == CANVAS_PROJECT_ROOT or text.startswith(CANVAS_PROJECT_ROOT + "/")


def canvas_to_host(path, root=None):
    """A path the canvas spells under its own project root (`CANVAS_PROJECT_ROOT`, `/workspace`) as this host mounts the same tree: under `root`
    (default `projects_root()`); the two mirror each other 1:1 below it. A path that is not under the canvas root comes back as it is."""
    text = str(path or "")
    if not under_canvas_root(text):
        return text
    return (root or projects_root()).rstrip("/") + text[len(CANVAS_PROJECT_ROOT):]


def canvas_tree_path(path):
    """True for a safe absolute path under the canvas root (what a script the canvas's shell runs may be handed as its tree)."""
    text = str(path or "")
    return bool(text.startswith(CANVAS_PROJECT_ROOT + "/") and re.fullmatch(r"[A-Za-z0-9._/@-]+", text[len(CANVAS_PROJECT_ROOT) + 1:]))


def canvas_session_key():
    """The canvas's session key, under the one name `CANVAS_SESSION_KEY`. On a host with the canvas stack, `rigconf`
    falls back to the canvas's own env file and key file when nothing named it; in a container the environment answers."""
    value = _setting("CANVAS_SESSION_KEY")
    if value:
        return value.strip()
    try:
        import rigconf
        return str(rigconf.canvas_session_key() or "").strip()
    except Exception:                                              # noqa: BLE001 - rigconf absent (a container)
        return ""


# Where the canvas answers: one name, `CANVAS_URL`. A container is handed it by compose (`http://agent-canvas:8000`, the
# service name on the shared network); a host script reaches the same canvas on loopback. The default follows where this
# process runs, so rigcore imported on a host never dials a service name only a container can resolve.
_IN_CONTAINER = os.path.exists("/.dockerenv")
CANVAS_URL = _setting("CANVAS_URL", "http://agent-canvas:8000" if _IN_CONTAINER else "http://localhost:8000").rstrip("/")

# Both backends are served at once, because a Telegram token allows one polling process and Canvas
# still has to be evaluated against the legacy server. The choice is per topic, not per container.
# One backend. The records saying "app" stayed in the old bindings, so `use_backend` has to ignore them
# gently — otherwise every cycle would knock on a server that has been removed.
BACKENDS = {
    "canvas": {
        "base": CANVAS_URL,
        "suffix": "/api",
        # Canvas' own ingress injects a session key for its UI; an outside client sends it itself.
        "key": canvas_session_key(),
        "label": "canvas",
    },
}
# The default is canvas. `app` used to stand here, i.e. without an environment variable the bridge would
# talk to the old GUI, which no longer exists: everything would answer 404 and the reason would be obscure.
DEFAULT_BACKEND = _setting("OH_BACKEND", "canvas").strip().lower()
# Where the projects are mounted inside the Canvas container, so /project sets a real working_dir.
CANVAS_PROJECT_ROOT = _setting("CANVAS_PROJECT_ROOT", CANVAS_ROOT_DEFAULT).rstrip("/")
TOKEN = _setting("TG_BOT_TOKEN", "").strip()
ALLOWED = {c.strip() for c in _setting("TG_ALLOWED_CHATS", "").split(",") if c.strip()}
# The same shape as TG_ALLOWED_CHATS, for the sender rather than the room. Empty means the per-user gate
# is off and authorization is chat-level exactly as it was before this existed.
ALLOWED_USERS = {u.strip() for u in _setting("TG_ALLOWED_USERS", "").split(",") if u.strip()}
# Where the panel writes that list, and the only channel that reaches this process while it runs.
# `compose.yaml` passes `.env` with `env_file:`, so its values are baked into the container at create
# time and the file is not mounted - editing it changes nothing until the container is recreated, and
# recreating the bridge to add one id ends every conversation it is carrying. `./data:/data` is a
# volume, so this file is one the panel (on the host) and the bridge (in here) both hold open.
ALLOWED_USERS_FILE = _setting("ALLOWED_USERS_FILE", "/data/allowed-users.json")
STATE_PATH = _setting("STATE_PATH", "/data/state.json")
# Who wrote an uncommitted file in a project's main tree: one folder, appended to by the canvas hook (room), rig tools
# and `rig-dirt mine` (person), read only by rigcore.merge.dirt. In the bridge it sits on the canvas state mount.
DIRT_LEDGER_DIR = _setting("DIRT_LEDGER_DIR", os.path.join(os.path.dirname(STATE_PATH), "dirt-writes"))
POLL_SECONDS = float(_setting("POLL_SECONDS", "3"))
HISTORY_DEFAULT = int(_setting("HISTORY_MESSAGES", "12"))
# batch import can touch a dozen conversations at once, so its depth is separate
SYNC_HISTORY = int(_setting("SYNC_HISTORY_MESSAGES", str(HISTORY_DEFAULT)))
# For how long a deletion overrides somebody else's memory. Ten minutes — within that, other writers have
# certainly read the file at least once.
TOMBSTONE_TTL = float(_setting("TOMBSTONE_TTL", "600"))
# ---------------------------------------------------------------- language
#
# rig-bridge-2026-09-15: roughly 140 of this file's own nudge/warning/hand-off messages had been
# translated to Ukrainian directly on the live host (192.168.1.232, studio-bridge's bind-mounted
# bridge.py) and never carried back here - real, deliberate translation work, just never committed.
# The owner's decision: the repo's English stays the base language, but that Ukrainian work becomes
# the `uk` side of a real language switch instead of being discarded. This follows the shape of
# `review-server`'s own uk/en system (devtools-stacks/host-scripts/review-server, two dictionaries
# around its own "colQueue" block plus a `t(key)` lookup and a stored `appearance.lang` preference) -
# a reader who knows one should recognise the other - but is its own, separate mechanism: bridge.py's
# message set (Telegram nudges, budget warnings, hand-off prompts, messages injected into the coding
# agent's own conversation) is not review-server's (table headers, settings labels), and this
# container does not import review-server's code at all.
#
# Two differences from review-server's shape, both deliberate:
#   - the lookup function is `tr()`, not `t()` - this file already uses the bare name `t` as an
#     ordinary loop variable in a couple dozen places ("for t in tools", "NL.join("- " + t for t in
#     open_items...)"); naming the helper `t` would shadow silently in any of those scopes rather than
#     raise, so a different name was worth it here even though `t()` is the more obvious match to
#     review-server's own name.
#   - one flat MSG_EN/MSG_UK pair per language, not review-server's "unkeyed"/"partlyKeyed" split.
#     review-server needs that split because its strings are short table labels with positional
#     `{n}`-style tokens. Every message here is already written with Python's own `%` operator
#     ("%d files changed" % n) - that is this file's existing placeholder convention, so MSG_EN/MSG_UK
#     values keep it rather than inventing a `{n}` syntax, and `tr()` just applies `%` at lookup time.
#     A dict-keyword call (`tr(key, name=x)`) works too, for the rare template that wants named
#     substitution - Python's `%` operator already handles both without a second value shape.
#
# Extraction note: the divergence measured 2026-09-15 was concentrated in messages this bridge injects
# into the *coding agent's* own conversation (inject()/send_message()/push_goal()/ask_agent() - the
# functions with "nudge"/"ladder"/"handoff" in their names), not in the say()/say2() calls that talk
# to the Telegram operator - those were, with few exceptions (e.g. budget_watch()'s say(), carried over
# separately in 651ec3b), already Ukrainian in this repo's own tracked copy before tonight and were
# never part of the diff against live. This file's `HELP` text and most of its say2() responses are
# therefore untouched by this change and stay the Ukrainian literals they already were; only the sites
# that actually diverged from live are wired through MSG_EN/MSG_UK/tr() below.
#
# `bridge.py` runs inside the studio-bridge container, where `/etc/rig.conf` is not mounted (see
# rig_host_address()'s docstring for the fuller explanation) - so DEFAULT_LANG reaches here the same
# indirect way the other rig.conf facts already do: `rig-stack-env` fills it into studio-bridge/.env
# from /etc/rig.conf (defaulting to "en" itself when rig.conf has no such key), and compose.yaml
# passes it into the container as an environment variable. A fresh rig with no DEFAULT_LANG anywhere
# in its rig.conf therefore gets "en" here, and *this* rig - whose rig.conf already sets
# DEFAULT_LANG=uk - gets "uk", through the exact same lookup and no per-rig branch in this file.
DEFAULT_LANG = (_setting("DEFAULT_LANG", "en") or "en").strip().lower()
# Telegram accepts about twenty messages a minute into a group. We hold eighteen: the margin is cheaper
# than a lost message, and we used to lose them in batches — nobody read `retry_after`.
TG_PER_MIN = int(_setting("TG_PER_MIN", "18"))
# the-panel-is-where-a-card-lives: Telegram is optional. No token, TELEGRAM_OFF=1, or the flag file
# (for turning it off on a live rig without touching the token) - then nothing is sent and nothing waits.
TELEGRAM_OFF_FLAG = _setting("TELEGRAM_OFF_FLAG", "/data/telegram.off")
ROOMS_EVERY = float(_setting("ROOMS_EVERY", "30"))
ROOM_ERROR_FRESH = float(_setting("ROOM_ERROR_FRESH", "900"))
ROOM_IDLE_DROP = float(_setting("ROOM_IDLE_DROP", str(6 * 3600)))
# rig-core-2026-09-29-step-09: a bare literal, not an env constant, but moved here rather than left in
# `notify` - `rigcore.canvas` (L1) needs it too (`is_room_key()`), and `notify` (L3) is not a level
# canvas may import from (design section 3.2). Read by bridge.py's own `tg()` (unmoved, telegram
# cluster) as a bare name through `from rigcore.common.config import *`, same as before this step.
ROOM_CHAT = "room"
# ---------------------------------------------------------------- rig-panel-2026-09-24: the one gate
#
# The owner-facing half of what this bridge sends obeys the same panel settings rig-notify obeys on every
# host: the category switches (`notify_<category>`), the quiet hours (Europe/Kyiv) and the one destination
# for a digest. Replies to the owner's own command are never gated; the room's own conversation relay is
# never held, only sent silently inside quiet hours. Everything gated is recorded where the panel reads it.
GATE_DIR = os.path.dirname(_setting("STATE_PATH", "/data/state.json")) or "/data"
GATE_NOTICES = _setting("GATE_NOTICES", os.path.join(GATE_DIR, "notices-bridge.jsonl"))
# One line per merge with the gate state it passed (`rigcore.common.mergetruth`); on the host it is /opt/stacks/studio-bridge/data/merges.jsonl.
MERGE_LEDGER = _setting("MERGE_LEDGER", os.path.join(GATE_DIR, "merges.jsonl"))
GATE_HELD = _setting("GATE_HELD", os.path.join(GATE_DIR, "held-notices.json"))
# The version of the rules a merge gate judges by. A record stamps the version it was judged under (`test_rules`,
# `hygiene_rules`); a blocking verdict from an older version is measured once more on the next pass, whatever the head
# cache says. Bump it when a gate rule changes what a red or a finding means. 1: before the base comparison.
GATE_RULES = 2
# rigcore.onbase.failures_on_base: the tests failing on a project's dispatch base, per (project, base head) - the gate
# reads a red branch run against it ("red only where the base is red too").
BASE_FAILURES = _setting("BASE_FAILURES", os.path.join(GATE_DIR, "base-failures.json"))
RICH_TABLES = _setting("RICH_TABLES", "on").lower() != "off"
SUBAGENTS_DIR = _setting("SUBAGENTS_DIR", "/subagents")
# Permission to destroy development data: only the user writes it, through /dbreset.
DB_RESET_TOKEN = _setting("DB_RESET_TOKEN", "/canvas/allow-db-reset.json")
SHAPES_FILE = _setting("SHAPES_FILE", "/data/project-shapes.json")
HOOKS_PATH = _setting("HOOKS_PATH", "/hooks.json" if _IN_CONTAINER else "/root/canvas-workspace/hooks.json")
# How many consecutive 404s retire a goal record. The canvas answers 404 for a conversation it no
# longer has - after the container is recreated, or after a deliberate delete. One is not proof: a
# canvas restarting mid-request answers the same way, which is why the bindings loop below probes
# before it unbinds. Three in a row, across cycles, is.
GONE_404_LIMIT = int(_setting("GONE_404_LIMIT", "3"))
# How far apart two refusals must be to count as two answers rather than one. A single canvas restart
# refuses everything for as long as it takes to come up; three refusals five minutes apart do not
# describe a restart, they describe a conversation that is gone.
GONE_404_SPACING = float(_setting("GONE_404_SPACING_SECONDS", "300"))
# How often the bridge checks its own goal records against the canvas. One request per record per
# sweep - fewer than the polling it ends, and unlike that polling it converges: a record the canvas
# has forgotten is asked about three times and then never again.
RECORD_SWEEP_SECONDS = float(_setting("RECORD_SWEEP_SECONDS", "600"))
# The root of the task trees. It lies in the exported directory, because that is the only file system shared
# by the application host and devtools — and so the path is the same on both sides. A git worktree holds
# absolute paths, so otherwise a tree created here would be unusable for running the tests there.
# The canonical path, identical on all three sides (the application host, devtools, the canvas container).
# `git worktree add` remembers the repository's path **absolutely**, so a tree created through
# `/workspace/...` would not be readable where the tests run: no such path exists on the application host.
CANON_ROOT = app_host_projects_root()
# The root of the trees by exactly this path, because it means the same directory both in canvas and in the
# agent's sandbox: canvas mounts /mnt/mega as /workspace, and the sandbox gets /mnt/mega/.worktrees as
# /workspace/.worktrees. The application host's absolute path does not exist in the sandbox, and a working_dir
# holding it silently became /workspace — i.e. the task edited master while the commits came from a branch it never saw.
WORKTREE_ROOT = _setting("WORKTREE_ROOT", CANVAS_PROJECT_ROOT + "/.worktrees")
# Native conversation trees (agent-server 1.43). Behind a flag until it is proven on real work:
# the old path stays working and comes back with one variable.
NATIVE_WORKTREE = _setting("NATIVE_WORKTREE", "on").strip().lower() not in ("0", "off", "no")
ECHO_WINDOW = float(_setting("ECHO_WINDOW", "1800"))
EVENT_WINDOW = int(_setting("EVENT_WINDOW", "400"))
# How many pages we agree to walk for one answer. We read from the newest end, so the first page already
# holds the newest matches; without this limit a request filtered by kind walked the whole conversation —
# a hundred and twenty calls for one question, and canvas began to answer in over forty seconds.
EVENT_PAGES = int(_setting("EVENT_PAGES", "4"))
TOOL_MODE = _setting("TOOL_EVENTS", "summary")   # summary | all | off
STREAM = _setting("STREAM_DELTAS", "on").lower() != "off"
STREAM_EDIT_SECONDS = float(_setting("STREAM_EDIT_SECONDS", "2.5"))
STREAM_STALE_SECONDS = float(_setting("STREAM_STALE_SECONDS", "90"))
# Thinking is a progress indicator, not a message thread: one bubble per conversation, edited.
THINK_EDIT_SECONDS = float(_setting("THINK_EDIT_SECONDS", "30"))
# Tool calls are progress, not messages: one bubble per conversation, edited in place.
TOOL_EDIT_SECONDS = float(_setting("TOOL_EDIT_SECONDS", "20"))
TOOL_TRAIL = int(_setting("TOOL_TRAIL", "12"))
# The owner's time zone is not a constant here: `rigcore.common.clock` resolves it on every use (RIG_TZ, else the machine's own zone).
# Measured on real runs: narrations are 120-250 chars, the occasional monologue 1290.
# 300 keeps nearly all of them whole without letting one line own the card.
THOUGHT_CHARS = int(_setting("THOUGHT_CHARS", "300"))
# The whole card must fit one Telegram message (4096); leave room for the header.
CARD_CHARS = int(_setting("CARD_CHARS", "3500"))
# Only used when the workspace cannot be listed at all; normally the projects are discovered.
PROJECT_FALLBACK = [x.strip() for x in _setting("PROJECTS", "").split(",") if x.strip()]
# Same: /shot needs a Playwright MCP, and there is no sensible address to guess
PLAYWRIGHT_MCP = _setting("PLAYWRIGHT_MCP", "")
AUTO_CLOSE_TOPIC = _setting("AUTO_CLOSE_TOPIC", "off").lower() == "on"
SHOTS_PER_TASK = int(_setting("SHOTS_PER_TASK", "20"))
# How long a "stuck" conversation must stay silent before it is worth interrupting the user.
STUCK_QUIET = float(_setting("STUCK_QUIET", "60"))
# How long a nudge counts for: a second loop inside this window means nudging is not working.
STUCK_WINDOW = float(_setting("STUCK_WINDOW", "900"))
# One injected message at a time, per conversation. After an injection the agent needs a moment to
# start; until it does, the conversation still looks finished, and every injector would fire again.
INJECT_COOLDOWN = float(_setting("INJECT_COOLDOWN", "120"))
# Of the last BATCH_WINDOW terminal commands, how many may be lone reads before the bridge says so.
BATCH_WINDOW = int(_setting("BATCH_WINDOW", "12"))
BATCH_HINT_AT = int(_setting("BATCH_HINT_AT", "9"))
NUDGE_LIMIT = int(_setting("NUDGE_LIMIT", str(_budgets.NUDGE_LIMIT)))
NOTES_FILE = _setting("NOTES_FILE", "/data/project-notes.json")
HEAVY_STEP_TOKENS = float(_setting("HEAVY_STEP_TOKENS", "80000"))
# rig-canvas-2026-09-16: every loop guard above keys on *repetition* (`repeated_action` needs three
# byte-identical summaries; `stuck_recover` only runs once canvas itself says `stuck`/`error`). The
# measured failure - room `a82e6190`, 315 calls, 741 events, 13.7h, 0 commits - never tripped either:
# it stayed `running` the whole time, making differently-shaped calls (different file ranges, different
# greps) that never converged on a commit. This is the missing axis: not "is it looping", but "is it
# making a commit at all". Three rungs, same two-attempts-then-human shape as `stuck_recover`, gated
# behind a call-count threshold so `branch_is_empty()` (a `git` shell-out per project, via canvas's own
# `/bash/execute_bash_command`) is paid for at the thresholds, not every cycle.
#
# Numbers: the failure ran 315 calls. 50 is roughly six times earlier - enough room for a room to read
# its way into an unfamiliar file before its first commit (normal), not enough to spend an hour doing
# it (not). 100 and 150 are roughly double and triple the first, per the plan's own calibration note;
# tune against the first real runs rather than treat these as fixed.
NO_COMMIT_RUNG1 = int(_setting("NO_COMMIT_RUNG1", "50"))
NO_COMMIT_RUNG2 = int(_setting("NO_COMMIT_RUNG2", "100"))
NO_COMMIT_RUNG3 = int(_setting("NO_COMMIT_RUNG3", "150"))
# A room cannot see its own step limit or the call ceiling (rig-canvas-2026-09-22-a-room-cannot-see-how-much-budget-it-has-left: room
# 902c23b8 ran 300 steps, 4 writes, none to source). The bridge tells it once at each of these shares of the larger-used limit
# (`common.budget`, `nudges.nudge_budget`): three short messages a life, appended at the end of the history so the cached prefix stays.
# "off" switches it off.
BUDGET_RUNGS = _setting("BUDGET_RUNGS", "0.5,0.75,0.9")
CHECKPOINT_SECONDS = int(_setting("CHECKPOINT_SECONDS", "600"))   # a running room's dirty tree is committed (wip:) at most this often
# 45 min: see above. The silent rung - no event of any kind while the status says `running`.
STALL_SILENT_SECONDS = float(_setting("STALL_SILENT_SECONDS", "2700"))
# 90 min: the silent rung for a room whose newest progress event is an ActionEvent with no ObservationEvent after it - a
# tool call in flight (an e2e run, a build) is busy, not silent. Measured 2026-10-11 on 109: room 4301e134 `running`, its
# newest event a TerminalAction `yes` 32 min old with no observation; rooms 60c7b25c and 066654c0 were cycled
# interrupt->run twice and given up on at the 45 min rung with no gateway error and no error event in their logs. A tool
# that really hangs is still caught, only later.
STALL_TOOL_SECONDS = float(_setting("STALL_TOOL_SECONDS", "5400"))
# 10 min: the sharp rung - the newest event is an error the server itself published.
STALL_ERROR_SECONDS = float(_setting("STALL_ERROR_SECONDS", "600"))
# How many times we try to lift a room before handing it to a person.
STALL_REVIVE_TRIES = int(_setting("STALL_REVIVE_TRIES", str(_budgets.STALL_REVIVE_TRIES)))
# How long to wait for `interrupt` to actually move the room out of `running`.
STALL_SETTLE_SECONDS = float(_setting("STALL_SETTLE_SECONDS", "12"))
# How long after a revive we wait for the room to prove it took, before calling that attempt failed.
# Two p99 gaps of the measured room: a revived room that is working writes something well inside it.
STALL_PROOF_SECONDS = float(_setting("STALL_PROOF_SECONDS", "600"))
# ---------------------------------------------------------------------------------------------------
# rig-bridge-2026-09-22-a-reviewer-is-watched-by-nothing
#
# Everything that keeps a room alive - `recover_conversation` (lane-wait, quota tier-switch, condense)
# - hangs off `events_loop`'s walk of `STATE["bindings"]` plus `supervised_rooms()`. A reviewer is
# created `no_topic=True` and never enters either: measured 2026-09-22, three reviewers of the same
# room died unattended in under two hours, two of them on exactly the condition `wait_for_lane` already
# handles for a bound room (`Invalid model name passed in model=review`, `LANE_MISSING_MARKS`) - neither
# reviewer was ever offered it. `stall_watch()` above already reaches reviewers (it walks every
# conversation the canvas lists, not only bound ones) - measured later the same day catching a silent
# reviewer - so this adds only what stall_watch does not cover: the lane/quota/condense path, which
# `recover_conversation` gates on an error DETAIL from the room's own event stream, not on silence.
#
# Walking children rather than binding them (the second of the two shapes the task file names): a
# reviewer's link to its parent is `tags.reviewof` (or the goal record's own `review_of`, written by
# `start_reviewer`) - `parent_conversation_id` is `None` by construction, per that function's own
# comment, so it was never a usable key here. Keyed by the reviewer's own cid (`"reviewer:" + cid`),
# not the parent's - a reviewer gets its own recovery budget and lane-wait state, not one shared with
# the room it is reading, which is exactly the "still open" decision the task file leaves unresolved
# for whoever binds them; this answers it by giving each reviewer its own identity, the same as any
# other room recover_conversation already handles.
REVIEWER_WATCH_EVERY = float(_setting("REVIEWER_WATCH_EVERY_SECONDS", "180"))
# A live reviewer is told where it stands against its step limit (`supervise.reviewpace`, the `BUDGET_RUNGS` rungs) at most this often: one events read per reviewer.
REVIEWER_PACE_EVERY = float(_setting("REVIEWER_PACE_EVERY_SECONDS", "20"))
# The same test call made this many times since the last change to the tree is a loop (`common.testruns.repeated_run`, `supervise.testloop`): the answer does not change until the code does. 0 switches it off.
REPEAT_TEST_AT = int(_setting("REPEAT_TEST_AT", "3"))
# No default: someone else's LiteLLM is not at this rig's address, and a wrong URL fails obscurely
LITELLM_URL = _setting("LITELLM_URL", "").rstrip("/")
LITELLM_KEY = _setting("LITELLM_KEY", "")
# The canvas SDK's own LLM client, as the rig sets it on every room it creates or switches. `num_retries` is the SDK's
# TOTAL attempts (tenacity `stop_after_attempt`), not the retries after the first: the earlier value 1 meant a single attempt and no
# retry at all, so a gateway restart (down ~20-33 s, 59 in 3 days, 2026-10-15..17) ended every call that was in flight as a
# `ConversationErrorEvent` "Connection error" (58 in 22 of 42 rooms in 2 days). Six attempts with waits of 8, 16, 30, 30, 30 s
# (the SDK's multiplier 8, clipped to the min and max below) ride out 114 s of outage. A step that fails every time costs at
# most 6 x 270 s + 114 s ~ 29 min, inside the bridge's 45 min silence rung. The timeout stays just above the gateway's chain
# deadline (240 s + 30 s for the answer to travel back) so a chain that is still working is not hung up on.
SDK_LLM_RETRIES = int(_setting("SDK_LLM_RETRIES", "6"))
SDK_LLM_TIMEOUT = int(_setting("SDK_LLM_TIMEOUT", "270"))
SDK_LLM_RETRY_MIN_WAIT = int(_setting("SDK_LLM_RETRY_MIN_WAIT", "8"))
SDK_LLM_RETRY_MAX_WAIT = int(_setting("SDK_LLM_RETRY_MAX_WAIT", "30"))
SDK_LLM_RETRY_MULTIPLIER = float(_setting("SDK_LLM_RETRY_MULTIPLIER", "8"))
TRANSCRIBE_MODEL = _setting("TRANSCRIBE_MODEL", "transcribe")
POLL_RUNNING = float(_setting("POLL_RUNNING", "3"))
# How many seconds each active conversation adds. Polling is 98% of the load on the canvas API (measured:
# 1492 of 1516 requests in 15 minutes), and the card in the chat is refreshed no more than once every 20 seconds anyway.
POLL_PER_ACTIVE = float(_setting("POLL_PER_ACTIVE", "3"))
POLL_IDLE = float(_setting("POLL_IDLE", "4"))
POLL_DONE = float(_setting("POLL_DONE", "15"))
# A room nothing moves (finished, errored, stuck, paused, deleting) is asked again after half the time it has been quiet, never sooner than POLL_DONE and never later than this:
# 2026-10-21 the bridge read the events of ~15 such rooms every 15 s for days (9,877 "stopped at 4 pages" lines, one canvas request per page). On 2026-11-13, 44 of 44 bound conversations were settled and none active; the bridge made 23,862 Canvas HTTP requests in 30 minutes, mostly from its polling client. Increase the fallback poll cap to 15 minutes; the Canvas webhook still wakes a room immediately when it changes.
POLL_SETTLED_CAP = float(_setting("POLL_SETTLED_CAP", "900"))
QUIET_SECONDS = float(_setting("POLL_QUIET_SECONDS", "300"))
ASK_BUTTONS = _setting("ASK_BUTTONS", "on").lower() != "off"
# How long to wait for a person when the agent gave a recommendation but named no deadline.
ASK_DEFAULT_WAIT = int(_setting("ASK_DEFAULT_WAIT", "10"))
BUDGET_WARN_AT = float(_setting("BUDGET_WARN_AT", "0.8"))
BUDGET_CHECK_SECONDS = float(_setting("BUDGET_CHECK_SECONDS", "600"))
# rig-bridge-2026-09-15: `/spend/logs` is an admin-only route in this LiteLLM version and this key is a
# plain virtual key - every call here drew a 401 (130 of them in the 24h this was measured, one every
# BUDGET_CHECK_SECONDS). The 401 body still parsed as JSON, `isinstance(rows, list)` was False, the row
# loop ran zero times, and `used` was structurally 0.0 forever - `0.0 < cap * 0.8` is always true, so
# this warning could not have fired since it was written. See rig/.a-budget-warning-that-could-never-fire.py
# for the full account of why `usage.json` was chosen over granting this key an admin role.
USAGE_JSON = _setting("USAGE_JSON_PATH", "/usage.json")
# The gateway is not reachable the way app hosts are (see the module docstring of `rig-run`): this is a
# dedicated key whose forced command on 104 accepts exactly one verb. Unset = the button says so rather
# than failing silently.
RIG_CHECK_SSH = _setting("RIG_CHECK_SSH", "")          # e.g. root@192.168.1.162
RIG_CHECK_KEY = _setting("RIG_CHECK_KEY", "/data/keys/rig-check")
# Generous: the measured check is ~170 s and this only bounds a detached thread, never a callback.
RIG_CHECK_TIMEOUT = float(_setting("RIG_CHECK_TIMEOUT", "900"))
# Snapshots of the working tree and the goal memory: it holds the changes of previous runs, because we have no
# commits. The constant was once carried off by the removal of a dead function — it stood between it and the next `def`.
SNAP_DIR = goal_dir(os.path.join(os.path.dirname(STATE_PATH), "run-snapshots"))   # RIG_GOAL_DIR, or one of its old names


def rig_host_address():
    """This rig's own host address, out of what compose passes in - never a literal.

    `bridge.py` runs inside the `studio-bridge` container, where `/etc/rig.conf` is not mounted and
    `rigconf` is not importable, so the host-side shape `rigconf.get(NAME, "") or host_address()`
    (`canvas-mcp-servers:169`) cannot be used here as it stands. The same answers arrive one
    indirection further along instead: `studio-bridge/compose.yaml` passes `SK_MCP_URL`, `LITELLM_URL`
    and `OH_BASE_URL` in from the stack's `.env`, which `rig-stack-env` fills out of `/etc/rig.conf`.
    Each of the three is `http://<this rig's host>:<port>`, so the host part of whichever one speaks
    is this rig's own address.

    Only a dotted quad is taken, and loopback is refused. `CANVAS_URL` is deliberately not on the
    list: it is a docker service name (`http://agent-canvas:8000`) - this container's neighbour, not
    this rig's host - and a service name in a link handed to a person leads nowhere.

    `""` when nothing here names it, and that empty answer is the point rather than a gap. `rig-host-29`
    measured what the alternative costs: a fresh rig inherits `192.168.1.232` and then dials, and
    *shows its owner*, another rig's machine, silently. `oh-verify-infra` took the same decision for
    `APPHOST` in `e0e9fe5` - skip, and say why - rather than guess.
    """
    import ipaddress
    from urllib.parse import urlparse
    for name in ("SK_MCP_URL", "LITELLM_URL", "OH_BASE_URL"):
        raw = (_setting(name) or "").strip()
        if not raw:
            continue
        try:
            address = ipaddress.IPv4Address(urlparse(raw).hostname or "")
        except Exception:                                        # noqa: BLE001
            continue
        if address.is_loopback or address.is_unspecified:
            continue
        return str(address)
    return ""


def rig_url(port, path=""):
    """`http://<this rig's host>:<port><path>`, or `""` when this rig's own address is unknown."""
    host = rig_host_address()
    return "http://%s:%s%s" % (host, port, path) if host else ""


# Where the "view the changes" button leads: the review page on this same rig. `rig-host-29` measured
# this line on a fresh host as one of the fourteen values a process reads that name *this* rig. It is
# the worst-placed of them: `REVIEW_URL` is in no `.env` and in no compose file, so the literal was
# never a fallback - it was the value, on every rig, and it is the URL of a button a person presses.
# Derived from this rig's own configuration now, and when that is silent the button is dropped rather
# than offered to somebody as a link into another rig's panel.
REVIEW_URL = _setting("REVIEW_URL", "") or rig_url(_setting("REVIEW_PORT", "8099"))
REVIEW_DIR = _setting("REVIEW_DIR", os.path.join(os.path.dirname(STATE_PATH), "reviews"))
# an-auto-merge-project-merges-a-rooms-branch-by-itself: the conditions rig-panel-2026-09-26 names,
# all of them, before a room's branch is ever merged without a click. Every helper below reads the
# tree, changes nothing - the same discipline `card_merge_note`'s own `git merge-tree` already keeps.
AUTOMERGE_DELAY_MINUTES = int(_setting("AUTOMERGE_DELAY_MINUTES", str(_waits.AUTOMERGE_DELAY_MINUTES)))
# rig-bridge-2026-09-29-auto-merge-counts-lines-instead-of-asking-whether-the-review-read-them: the
# hard 20/400 cap almost nothing real fit is now only the runaway ceiling (`automerge_runaway_cap()`),
# not the whole condition - "did the review cover the diff" is asked directly instead. Default raised
# to 200/5000 accordingly; still overridable per project (env, or project-policy.json).
AUTOMERGE_DIFF_FILE_CAP = int(_setting("AUTOMERGE_DIFF_FILE_CAP", "200"))
AUTOMERGE_DIFF_LINE_CAP = int(_setting("AUTOMERGE_DIFF_LINE_CAP", "5000"))
# How many steps we allow a goal. A message gives one turn and the conversation stops; a goal holds the work
# until its condition is met. Measured: 15 actions for two messages against 36 in three minutes under a goal.
GOAL_ITERATIONS = int(_setting("GOAL_ITERATIONS", "200"))
# How many times we reissue a goal. A run that closed not one item in six goals will not close one in seven —
# after that a person should look.
GOAL_REDRIVES = int(_setting("GOAL_REDRIVES", str(_budgets.GOAL_REDRIVES)))
# How many seconds to wait between attempts to bring a goal back. The poller walks often, and the work takes minutes.
GOAL_COOLDOWN = int(_setting("GOAL_COOLDOWN", "300"))
TAGS_RETRY = float(_setting("TAGS_RETRY_SECONDS", "120"))
# For how many hours a claim stays valid without events in the conversation. A dead task must not hold a project forever.
CLAIM_STALE_HOURS = float(_setting("CLAIM_STALE_HOURS", "6"))
# After how many events it is time to hand a conversation over. Measured: after ~1200 events a step weighs 90k+
# tokens, and the condenser only squeezes harder what already does not fit. One conversation grew to 3178 before
# I moved it by hand.
HANDOVER_EVENTS = int(_setting("HANDOVER_EVENTS", "1200"))
# s4 clean rounds: the same event count as the ceiling handover, at half of it.
CLEAN_ROUND_EVENTS = int(_setting("CLEAN_ROUND_EVENTS", str(HANDOVER_EVENTS // 2)))
CLEAN_ROUNDS_OFF = _setting("CLEAN_ROUNDS_OFF", "") == "1"
WATCH_SCRIPT = _setting("WATCH_SCRIPT", "/data/tools/goal-watch.py")
# The step limit of a room made for a task (the panel button, rig-autodispatch): one number for the rig, not a literal in the dispatcher. The panel's step ring
# (`rigcore.panel.now.STEP_BUDGET`), the splitter's "spent its budget" mark (`split.MAX_ITER_CALLS`) and the second ceiling below are all derived from it.
TASK_ITERATIONS = int(_setting("TASK_ITERATIONS", "300"))
# The action budget of a task room (`common.actionbudget`): the actions the ACTION_BUDGET_PERCENT-th rank of the merged rooms of the last ACTION_BUDGET_DAYS days needed (heir-assisted ones left out),
# between ACTION_BUDGET_FLOOR and the step limit above (its ceiling: no second literal). A room past it with no green run is ended and its stage goes to the re-split.
ACTION_BUDGET_PERCENT = int(_setting("ACTION_BUDGET_PERCENT", str(_budgets.ACTION_BUDGET_PERCENT)))
ACTION_BUDGET_FLOOR = int(_setting("ACTION_BUDGET_FLOOR", str(_budgets.ACTION_BUDGET_FLOOR)))
ACTION_BUDGET_MIN_ROOMS = int(_setting("ACTION_BUDGET_MIN_ROOMS", str(_budgets.ACTION_BUDGET_MIN_ROOMS)))
ACTION_BUDGET_MARGIN = int(_setting("ACTION_BUDGET_MARGIN", str(_budgets.ACTION_BUDGET_MARGIN)))
ACTION_BUDGET_DAYS = int(_setting("ACTION_BUDGET_DAYS", str(_budgets.ACTION_BUDGET_DAYS)))
# The same rule, earlier for a room that is not getting anywhere: at ACTION_BUDGET_NO_PROGRESS_PERCENT of the budget, with no progress (an edit that changed the tree's diff, or a green run)
# in the last ACTION_BUDGET_PROGRESS_WINDOW_PERCENT of its actions, the cut falls (`common.actionbudget.stalled`); a room that made progress goes on to the whole budget.
ACTION_BUDGET_NO_PROGRESS_PERCENT = int(_setting("ACTION_BUDGET_NO_PROGRESS_PERCENT", str(_budgets.ACTION_BUDGET_NO_PROGRESS_PERCENT)))
ACTION_BUDGET_PROGRESS_WINDOW_PERCENT = int(_setting("ACTION_BUDGET_PROGRESS_WINDOW_PERCENT", str(_budgets.ACTION_BUDGET_PROGRESS_WINDOW_PERCENT)))
# rig-bridge-2026-09-27-a-running-room-has-no-ceiling-once-given-more-steps
#
# Measured: `af4b7d15` (pie-js-12) was still `execution_status: running` 65.6 hours after dispatch,
# 385 main-agent calls against a `max_iterations` of 300 measured on every room checked - so it had
# already hit `MaxIterationsReached` once, been given more steps by the panel's own card, and kept
# going with no second check of any kind (`maybe_auto_handover` returns `None` outright unless
# `status in ("finished", "error")`, read from the function body before this patch). The panel's
# existing card for the *first* wall (`MaxIterationsReached` -> requeue/abandon) is untouched by this;
# this is the second wall nothing re-applies after a room is let past the first one.
#
# The second ceiling is the calls of the room chain (a second bound, 24 h since the branch's last commit, `SECOND_CEILING_HOURS`, was never measured and was
# removed 2026-10-23: this and the no-commit rungs cover the same case):
#   * SECOND_CEILING_CALLS = 2 * 300 = 600: `max_iterations` is 300 on every room this rig has
#     checked (`af4b7d15`, `0c6429f5`, `1e162f29`, `0b043ca4`, `dd27b3bd` - docs/research/2026-09-27-
#     why-rooms-do-not-finish.md); a room already at 385 has been given more once, so the next natural
#     line is being given the *whole* budget a second time over, at 600.
SECOND_CEILING_CALLS = int(_setting("SECOND_CEILING_CALLS", str(2 * TASK_ITERATIONS)))      # the whole step budget a second time over (600 at the 300 default)
# The same finding as `REVIEW_URL` above, and the same answer. This one *is* passed in by
# `studio-bridge/compose.yaml` (`- SK_MCP_URL=${SK_MCP_URL}`) out of a `.env` that `rig-stack-env` fills
# from `/etc/rig.conf`, so on a provisioned rig the environment answers and nothing has to be derived.
# The literal only ever spoke where the variable was missing - which is exactly the case in which
# naming another rig's serverkit does the most harm, because that one runs commands.
SK_MCP_URL = _setting("SK_MCP_URL", "") or rig_url(_setting("SK_MCP_PORT", "8933"), "/mcp")
BRIEF_TOOL = _setting("BRIEF_TOOL", CANVAS_PROJECT_ROOT + "/.tools/project-brief")
# ---------------------------------------------------------------------------------------------------
# a-room-ends-with-a-card-the-owner-can-open (2026-09-23). The card a room ends with - the review's
# verdict or the merge question - is the one message the owner acts on, and it was sent and forgotten:
# no message id was kept, so nothing could reply under it or update it; it carried no way to see the
# branch running; and a branch whose demo does not even build (pie-js-15 902c23b8: tsc "Cannot find
# name 'DrawMode'") was found only by somebody running the preview by hand.
#
# Every card is now recorded in its own small file, cards/<cid>.json beside the goal records - not in
# the goal record, because goal-watch writes that record back from a copy it read before the card went
# out, and the id would be lost the same second. Notes thread under the card by that id; the card's
# preview line is edited in place when the preview is ready, has failed, expired or was removed.
#
# The preview lives 240 minutes - sk-run's own ceiling for a temporary stack - and is not renewed on a
# timer. Each one is a built image plus a container with a 1 GB limit on VM 105, the host that also
# serves the live kontrl and vicus and has stalled on memory before (host_memory, the NFS reclaim
# deadlock). A card can wait for days (0c6429f5's did); a timer keeping its preview alive would hold
# that memory for nobody. So: built when the card goes out, rebuilt when a card goes out for a new head,
# removed when the card is answered or the branch is merged or gone, and brought back by one button
# under the card once it has expired.
CARD_PREVIEW_MINUTES = max(1, min(240, int(_setting("CARD_PREVIEW_MINUTES", "240") or 240)))
# How many previews may stand at once, and how long a finished room's preview may outlive it (rigcore.previewgc). Measured
# 2026-10-11: 12 preview stacks, seven of them for rooms that no longer existed, ended in docker's "all predefined address
# pools have been fully subnetted" - the network a room's own preview needed could not be made.
PREVIEW_MAX = max(1, int(_setting("PREVIEW_MAX", "6") or 6))
PREVIEW_FINISHED_HOURS = float(_setting("PREVIEW_FINISHED_HOURS", "6") or 6)
# How many steps we allow a reviewer. Those that finished spent 34-78; those that ate the purse did not stop at
# all.
REVIEW_ITERATIONS = int(_setting("REVIEW_ITERATIONS", "80"))
# How many reviewers may be sent to one task on one branch while not a single verdict comes back.
# Measured 2026-09-22: room `964ba9db` (jqfsm-01-crlf-drift) had collected eight, one every 15-60
# minutes, every one of them `error`, while the task's own `review_rounds` stood at 1 the whole time -
# seven of the eight read nothing and said nothing, and a ninth was on its way. Nothing counted them:
# `reviewer_alive()` answers "is one reading right now", which is False the moment the previous one
# dies, and that is exactly the moment the next one is started.
# The count is of starts that produced no verdict, never of starts: a task that really does go three,
# four, five rounds of "changes -> fix -> read again" raises `review_rounds` on each of them, so it is
# never capped by this.
REVIEW_MAX_VOID = int(_setting("REVIEW_MAX_VOID", "3"))
REVIEW_STALE_MINUTES = int(_setting("REVIEW_STALE_MINUTES", "10"))
# rig-bridge-50: measured live, two reviewer conversations reported `execution_status == "finished"`
# after 11s and 26s with no verdict tool ever called, while a genuine reviewer on the same room and
# branch took ~2.5 minutes. A `finished` arriving this fast is not a real "no verdict" - it is the
# conversation reporting done before it has done any of the reviewing work `finished` is supposed to
# mean. Below this age, `reviewer_verdict` holds off calling it terminal.
REVIEW_MIN_SECONDS = int(_setting("REVIEW_MIN_SECONDS", "30"))
FINDINGS_DIR = _setting("FINDINGS_DIR", os.path.join(projects_root(), ".tools", "findings"))
AUTO_FIX_ROUNDS_MAX = int(_setting("AUTO_FIX_ROUNDS_MAX", str(_budgets.AUTO_FIX_ROUNDS_MAX)))
REVIEW_ROUNDS_MAX = int(_setting("REVIEW_ROUNDS_MAX", str(_budgets.REVIEW_ROUNDS_MAX)))
# rig-bridge-2026-09-27-old-changes-verdicts-never-loop: the fix loop above fires only inside
# `collect_reviewer_verdicts()`, at the moment a *new* verdict comes in - a `changes` verdict recorded
# before the loop was installed (2026-09-26 ~23:xx) is never revisited, because nothing about it ever
# changes again on its own. Measured: the owner had to press "fix" by hand for 3fb8ede1, ea78bf37 and
# c19f5a55 - three rooms sitting on a `changes` verdict with real findings and no `auto_fix_rounds` at
# all. This is the bounded sweep that catches the rest of them, on start and hourly thereafter.
STALE_CHANGES_SWEEP_SECONDS = float(_setting("STALE_CHANGES_SWEEP_SECONDS", "3600"))
# rig-bridge-2026-09-27-stale-sweep-defects: the panel's own recommendation (`/api/tasks`,
# `pick_recommended_attempt()`) is read off this host, not recomputed - the sweep must never rank an
# attempt differently than the card the owner is actually looking at.
#
# rig-repo-2026-09-27-rig-code-falls-back-to-this-rigs-addresses: no default here - this file is
# published (free-llm) and a hardcoded LAN address would be this rig's own, wrong on any other
# one. Set through the same `.env` every other address in this container comes through
# (`compose.yaml`'s own `PANEL_BASE_URL=${PANEL_BASE_URL:-}`) - on 109 that is
# `http://192.168.1.232:8099`, this rig's own panel; unset anywhere else, the feature it gates just
# does not run, once, with a name in the log instead of a guess.
PANEL_BASE_URL = _setting("PANEL_BASE_URL", "")
# rig-bridge-2026-09-29-a-fix-that-failed-once-goes-to-a-smarter-model (second half): a room that
# stops with nothing to show for it is not the same as a room that tried and lost - measured
# 2026-09-28, 8f4423be (kontrl-ts-16e), f54fe6b0 (pf-03: "No changes... we likely cannot run tests")
# and 6bd9c23a (pie-js-14: "significant change", blocked) all called `outcome` inside their first ~30
# calls, on the same lane (nvidia_nim/openai/gpt-oss-20b), having committed nothing at all. Continued
# once, on the stronger lane, with its own excuse quoted back at it and the one rule that recurs in
# every one of these transcripts.
GAVE_UP_EARLY_CALLS_MAX = int(_setting("GAVE_UP_EARLY_CALLS_MAX", "30"))
GAVE_UP_EARLY_SWEEP_SECONDS = float(_setting("GAVE_UP_EARLY_SWEEP_SECONDS", "3600"))
STALE_RUN_SWEEP_SECONDS = float(_setting("STALE_RUN_SWEEP_SECONDS", "3600"))
STATIC_REVIEW_TOKEN_CAP = int(_setting("STATIC_REVIEW_TOKEN_CAP", "60000"))
ARBITER_DAILY_CAP = int(_setting("ARBITER_DAILY_CAP", "5"))
# a-reviewer-is-created-idle-and-never-runs: how long a reviewer may sit in `idle` or `error` (a
# transient, retryable gateway failure looks exactly like this - see the module docstring of the patch
# that added this) before it gets one retry message, and how long after that retry before it is dropped.
REVIEWER_STUCK_GRACE_MINUTES = int(_setting("REVIEWER_STUCK_GRACE_MINUTES", "15"))
CONFLICT_ITERATIONS = int(_setting("CONFLICT_ITERATIONS", "100"))
# A room create is attempted this many times (a slow filesystem timing out the worktree is a 5xx and passes), `CREATE_BACKOFF` seconds apart.
CREATE_ATTEMPTS = int(_setting("CREATE_ATTEMPTS", "3"))
CREATE_BACKOFF = float(_setting("CREATE_BACKOFF", "5"))
# The agent profiles by stack and the non-worker roles (written by `canvas-worker-profiles`), and the panel token a container sends the panel.
WORKER_TOOL_PROFILES = _setting("WORKER_TOOL_PROFILES", "/etc/openhands/worker-tool-profiles.json")
PANEL_TOKEN_FILE = _setting("PANEL_TOKEN_FILE", "/panel-token")
REFUSAL_STREAK_NEED = int(_setting("REFUSAL_STREAK_NEED", "4"))
# Two switches spent on one refusal streak, then a person looks - the same shape as
# `STALL_REVIVE_TRIES` and `recovery_budget`'s own `RECOVERY_LIMIT`: bounded, not infinite.
REFUSAL_SWITCH_LIMIT = int(_setting("REFUSAL_SWITCH_LIMIT", str(_budgets.REFUSAL_SWITCH_LIMIT)))
# NOT here: "no deployments available for selected model" - that one is LLMRateLimitError, a
# provider-set cooldown that can run into days, not an absent-from-router condition. It goes to
# , where the answer is to switch models, not to wait one out. Traced on
# 964ba9db/decbf9ea/1e162f29, 2026-09-22: this exact text matched neither list, so
# recover_conversation() fell through with nothing attempted at all - not "waited and gave up",
# nothing.
# Sized on what actually ends a lane's absence, re-derived 2026-09-22 because the number this used to
# rest on was deleted that day. The previous figure was justified purely as being longer than the
# gateway's hour-long deferral - that was `litellm-reload`'s `DEFER_MAX_SECONDS = 3600`, removed by
# `rig-model-2026-09-22-the-restart-is-deferred-an-hour-to-protect-what-it-then-kills`; the deferral is
# now bounded by the unit's own `TimeoutStopUSec`, live at 2min 30s.
#
#   * config declares the lane, only the router is short of it -> `litellm-reload`'s missing-lane bypass
#     restarts at once and does not defer. Under a minute.
#   * the config itself lacks the lane -> `model-guard` repairs it, `OnUnitActiveSec=45min` (its own
#     docstring still says twenty; the timer is what this rests on).
#   * that restart waits at most the drain, `TimeoutStopSec=150`, and reaches `Application startup
#     complete` in 9-11 s - four consecutive restarts measured 9, 10, 11 and 10 s.
#
# 45 min + 150 s + 11 s = 47.7 min, so an hour keeps twelve minutes of margin. `model-repair`
# (`OnUnitActiveSec=2h`) is deliberately outside it: a lane only a two-hourly sweep can restore is one
# this room should stop waiting for and report, which is the whole point of having a bound.
LANE_WAIT_MAX = float(_setting("LANE_WAIT_MAX_SECONDS", "3600"))
LANE_WAIT_CAP = float(_setting("LANE_WAIT_CAP_SECONDS", "600"))
ORPHAN_EVERY = float(_setting("ORPHAN_SCAN_SECONDS", "180"))
ORPHAN_FRESH_HOURS = float(_setting("ORPHAN_FRESH_HOURS", "24"))
# How long to wait before treating a conversation as ownerless. Three minutes: everything the bridge creates has
# a topic by then, and what was started past it will stay without a topic anyway.
ORPHAN_GRACE = float(_setting("ORPHAN_GRACE_SECONDS", "180"))
# How often to ask the application host about memory, and how rarely to repeat the same bad news.
HOST_WATCH_EVERY = float(_setting("HOST_WATCH_SECONDS", "300"))
HOST_REPEAT_AFTER = float(_setting("HOST_REPEAT_SECONDS", "3600"))
# Receiving events from canvas. Polling adds delay and 98% of the load on its API (measured: 1492 requests of
# 1516 in fifteen minutes), and the server can post events itself — all that is left is to hear them.
WEBHOOK_PORT = int(_setting("WEBHOOK_PORT", "8099"))
WEBHOOK_TOKEN = _setting("WEBHOOK_TOKEN", "")
# How long the loop waits when nobody wakes it. With webhooks this is a net, not the main path.
HOOK_IDLE = float(_setting("HOOK_IDLE_SECONDS", "15"))
GOAL_WATCH = _setting("GOAL_WATCH", "/data/tools/goal-watch.py")

# rig-bridge-2026-09-29 (operator addendum, item 3b): a branch whose head moved past its measured
# `test_head` (`run_still_valid()` - "потрібен новий") sat stale forever otherwise - nothing re-ran
# the gate on its own. Measured live: 16e641ba (kontrl-tariff-34) stuck exactly this way after its own
# escalation round (aa43442d) added commits past the last gate run.
REGATE_BUSY_STATES = _places.HANDS_ON


def held_secret_values():
    """The secrets this process holds (the gateway key, the bot token, the webhook token), read at call time: what `secretmask.mask` /
    `scrub.mask_known` are given as `values` by anything that sends text out (Telegram, a review packet). (`DB_RESET_TOKEN` is a file
    path, not a secret, and masking it would hide a path the owner is told.)"""
    return [str(globals().get(name) or "") for name in ("LITELLM_KEY", "TOKEN", "WEBHOOK_TOKEN")]


__all__ = ['held_secret_values', 'ACTION_BUDGET_DAYS', 'ACTION_BUDGET_FLOOR', 'ACTION_BUDGET_MARGIN', 'ACTION_BUDGET_MIN_ROOMS', 'ACTION_BUDGET_NO_PROGRESS_PERCENT', 'ACTION_BUDGET_PERCENT', 'ACTION_BUDGET_PROGRESS_WINDOW_PERCENT', 'ALLOWED', 'ALLOWED_USERS', 'ALLOWED_USERS_FILE', 'ARBITER_DAILY_CAP', 'ASK_BUTTONS', 'ASK_DEFAULT_WAIT', 'AUTOMERGE_DELAY_MINUTES', 'AUTOMERGE_DIFF_FILE_CAP', 'AUTOMERGE_DIFF_LINE_CAP', 'AUTO_CLOSE_TOPIC', 'AUTO_FIX_ROUNDS_MAX', 'BACKENDS', 'BASE_FAILURES', 'BATCH_HINT_AT', 'BATCH_WINDOW', 'BRIEF_TOOL', 'BUDGET_CHECK_SECONDS', 'BUDGET_RUNGS', 'BUDGET_WARN_AT', 'CANON_ROOT', 'CANVAS_PROJECT_ROOT', 'CARD_CHARS', 'CARD_PREVIEW_MINUTES', 'CHECKPOINT_SECONDS', 'CLAIM_STALE_HOURS', 'CLEAN_ROUNDS_OFF', 'CLEAN_ROUND_EVENTS', 'CONFLICT_ITERATIONS', 'DB_RESET_TOKEN', 'DEFAULT_BACKEND', 'DEFAULT_LANG', 'DIRT_LEDGER_DIR', 'ECHO_WINDOW', 'EVENT_PAGES', 'EVENT_WINDOW', 'FINDINGS_DIR', 'GATE_DIR', 'GATE_HELD', 'GATE_NOTICES', 'GATE_RULES', 'GAVE_UP_EARLY_CALLS_MAX', 'GAVE_UP_EARLY_SWEEP_SECONDS', 'GOAL_COOLDOWN', 'GOAL_ITERATIONS', 'GOAL_REDRIVES', 'GOAL_WATCH', 'GONE_404_LIMIT', 'GONE_404_SPACING', 'HANDOVER_EVENTS', 'HEAVY_STEP_TOKENS', 'HISTORY_DEFAULT', 'HOOKS_PATH', 'HOOK_IDLE', 'HOST_REPEAT_AFTER', 'HOST_WATCH_EVERY', 'INJECT_COOLDOWN', 'LANE_WAIT_CAP', 'LANE_WAIT_MAX', 'LITELLM_KEY', 'LITELLM_URL', 'MERGE_LEDGER', 'NATIVE_WORKTREE', 'NOTES_FILE', 'NO_COMMIT_RUNG1', 'NO_COMMIT_RUNG2', 'NO_COMMIT_RUNG3', 'NUDGE_LIMIT', 'ORPHAN_EVERY', 'ORPHAN_FRESH_HOURS', 'ORPHAN_GRACE', 'PANEL_BASE_URL', 'PLAYWRIGHT_MCP', 'POLL_DONE', 'POLL_IDLE', 'POLL_PER_ACTIVE', 'POLL_RUNNING', 'POLL_SETTLED_CAP', 'POLL_SECONDS', 'PREVIEW_FINISHED_HOURS', 'PREVIEW_MAX', 'PROJECT_FALLBACK', 'QUIET_SECONDS', 'RECORD_SWEEP_SECONDS', 'REFUSAL_STREAK_NEED', 'REFUSAL_SWITCH_LIMIT', 'REGATE_BUSY_STATES', 'REPEAT_TEST_AT', 'REVIEWER_PACE_EVERY', 'REVIEWER_STUCK_GRACE_MINUTES', 'REVIEWER_WATCH_EVERY', 'REVIEW_DIR', 'REVIEW_ITERATIONS', 'REVIEW_MAX_VOID', 'REVIEW_MIN_SECONDS', 'REVIEW_ROUNDS_MAX', 'REVIEW_STALE_MINUTES', 'REVIEW_URL', 'RICH_TABLES', 'RIG_CHECK_KEY', 'RIG_CHECK_SSH', 'RIG_CHECK_TIMEOUT', 'ROOMS_EVERY', 'ROOM_CHAT', 'ROOM_ERROR_FRESH', 'ROOM_IDLE_DROP', 'SDK_LLM_RETRIES', 'SDK_LLM_RETRY_MAX_WAIT', 'SDK_LLM_RETRY_MIN_WAIT', 'SDK_LLM_RETRY_MULTIPLIER', 'SDK_LLM_TIMEOUT', 'SECOND_CEILING_CALLS', 'SHAPES_FILE', 'SHOTS_PER_TASK', 'SK_MCP_URL', 'SNAP_DIR', 'STALE_CHANGES_SWEEP_SECONDS', 'STALE_RUN_SWEEP_SECONDS', 'STALL_ERROR_SECONDS', 'STALL_PROOF_SECONDS', 'STALL_REVIVE_TRIES', 'STALL_SETTLE_SECONDS', 'STALL_SILENT_SECONDS', 'STALL_TOOL_SECONDS', 'STATE_PATH', 'STATIC_REVIEW_TOKEN_CAP', 'STREAM', 'STREAM_EDIT_SECONDS', 'STREAM_STALE_SECONDS', 'STUCK_QUIET', 'STUCK_WINDOW', 'SUBAGENTS_DIR', 'SYNC_HISTORY', 'TAGS_RETRY', 'TELEGRAM_OFF_FLAG', 'TG_PER_MIN', 'THINK_EDIT_SECONDS', 'THOUGHT_CHARS', 'TOKEN', 'TOMBSTONE_TTL', 'TOOL_EDIT_SECONDS', 'TOOL_MODE', 'TOOL_TRAIL', 'TRANSCRIBE_MODEL', 'USAGE_JSON', 'WATCH_SCRIPT', 'WEBHOOK_PORT', 'WEBHOOK_TOKEN', 'WORKTREE_ROOT', 'rig_host_address', 'rig_url']
