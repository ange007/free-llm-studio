"""`rigcore.dispatch` - built by `rig/rigcore-move` (design section 4.1,
docs/research/2026-09-29-rig-core-module-design.md). Extend this docstring by hand with what
the module actually is; the tool only ever appends code below it."""
import json
import os
import re
import shlex
import threading
import time
import urllib.parse
from datetime import datetime
import requests

from rigcore import admission as _admission
from rigcore import canvas as _canvas
from rigcore import common as _common
import rigcore.common.backend as _backend
import rigcore.common.config as _config
import rigcore.common.diskcache as _diskcache
import rigcore.common.spendmeta as _spendmeta
import rigcore.common.waits as _waits
import rigcore.common.editsig as _editsig
import rigcore.common.roomburn as _roomburn
import rigcore.common.filestore as _fs
import rigcore.common.settings as _settings
import rigcore.common.i18n as _i18n
import rigcore.common.ladder as _ladder
import rigcore.common.projectkind as _projectkind
import rigcore.common.prompts as _prompts
import rigcore.common.quiescehold as _quiesce
import rigcore.common.state as _state
import rigcore.common.text as _text
from rigcore import gateway as _gateway
from rigcore import git as _git
from rigcore import needtools as _needtools
from rigcore import notify as _notify
from rigcore import outcome as _outcome
from rigcore import records as _records
from rigcore import room as _room
from rigcore import roomtask as _roomtask
import rigcore.common.policylock as _policylock


class _Why:
    """A profile's one-line description, rendered in the active language each time it is shown (the language can change while the process runs;
    the bridge formats `p["why"]` with `%s`)."""
    def __init__(self, text_id):
        self.text_id = text_id
    def __str__(self):
        return _i18n.t(self.text_id)


# Tool schemas are sent on every request, so what a topic does not need is pure overhead.
# Measured per set: browser_tool_set ~2300 tokens, context7 ~1253, serverkit ~1043, websearch ~443.
TOOL_PROFILES = {
    "full": {
        "tools": ["terminal", "file_editor", "task_tracker", "browser_tool_set",
                  "task_tool_set", "workflow_tool_set"],
        "mcp": ["serverkit", "context7", "websearch", "conversation"],
        "why": _Why("dispatch.profile_why.full"),
    },
    # Documentation and search cost 1673 tokens together and are what a model should reach for instead of
    # recalling an API from memory; they stay everywhere. Only the browser set is situational.
    "review": {
        # A reviewer without a file editor: the ban on editing must be a property of the toolset, not a request
        # in the text. `terminal` gives it the diff, `git log` and a grep for callers, and ServerKit gives it
        # a test run of its own — which is what made its verdict worth attention.
        "tools": ["terminal"],
        "mcp": ["serverkit"],
        "why": _Why("dispatch.profile_why.review"),
    },
    "dev": {
        "tools": ["terminal", "file_editor", "task_tracker", "task_tool_set"],
        # context7 costs 1231 tokens on every request and was called zero times in 3771 calls; it stays in
        # full and research keep it, where looking a library up is the point of the conversation.
        "mcp": ["serverkit", "websearch", "conversation"],
        "why": _Why("dispatch.profile_why.dev"),
    },
    "dev+browser": {
        "tools": ["terminal", "file_editor", "task_tracker", "browser_tool_set",
                  "task_tool_set", "workflow_tool_set"],
        # context7 costs 1231 tokens on every request and was called zero times in 3771 calls; it stays in
        # full and research keep it, where looking a library up is the point of the conversation.
        "mcp": ["serverkit", "websearch", "conversation"],
        "why": _Why("dispatch.profile_why.dev"),
    },
    "research": {
        "tools": ["terminal", "file_editor", "task_tracker", "task_tool_set", "workflow_tool_set"],
        "mcp": ["context7", "websearch", "conversation"],
        "why": _Why("dispatch.profile_why.research"),
    },
    "backend": {
        "tools": ["terminal", "file_editor", "task_tracker", "task_tool_set", "workflow_tool_set"],
        "mcp": ["serverkit", "websearch", "conversation"],
        "why": _Why("dispatch.profile_why.backend"),
    },
    "frontend": {
        "tools": ["terminal", "file_editor", "task_tracker", "browser_tool_set",
                  "task_tool_set", "workflow_tool_set"],
        "mcp": ["context7", "websearch", "conversation"],
        "why": _Why("dispatch.profile_why.frontend"),
    },
    "lite": {
        "tools": ["terminal", "file_editor"],
        "mcp": [],
        "why": _Why("dispatch.profile_why.lite"),
    },
}
# rig-prompts-2026-10-04-bridge-made-rooms-skip-the-worker-and-reviewer-profiles: the canvas agent profiles of
# the two non-worker roles the bridge creates (written by `canvas-worker-profiles` from the `roles` section of
# /etc/openhands/worker-tool-profiles.json). A worker heir uses its predecessor's own `agentprofile` tag.
REVIEWER_PROFILE = "reviewer"
RESOLVER_PROFILE = "resolver"
ROLE_PROFILES = (REVIEWER_PROFILE, RESOLVER_PROFILE)
AGENT_PROFILES_TTL = 300


def agent_profiles(fresh=False):
    """The agent profiles the canvas offers: ({name: id}, active profile id). Cached for `AGENT_PROFILES_TTL`; a dispatch that must not
    name a profile the canvas has since rewritten passes `fresh`. ({}, "") when the canvas cannot be asked."""
    def load():
        got = _canvas.oh_get("/agent-profiles") or {}
        return ({str(row.get("name") or ""): str(row.get("id") or "")
                 for row in (got.get("profiles") or []) if isinstance(row, dict)}, str(got.get("active_agent_profile_id") or ""))
    try:
        return load() if fresh else _common.cached("agent-profiles", AGENT_PROFILES_TTL, load)
    except Exception as e:                                        # noqa: BLE001
        _common.log("profile:", "the profile list could not be read: %s" % str(e)[:100])
        return {}, ""


def agent_profile_id(name, fresh=False):
    """The canvas id of agent profile `name`, "" when the canvas does not offer it or cannot be asked."""
    name = str(name or "").strip()
    return agent_profiles(fresh)[0].get(name, "") if name else ""


# What a room built from the settings carries before its first step over a worker profile's: 40-43k against
# 15-18k provider tokens (rig/prefix-measure.py, spend log 2026-10-06).
FULL_PREFIX_EXTRA_TOKENS = 25000
# The two trees this rig keeps libraries in: a task room there has no ServerKit application behind it. One definition for every room.
LIBRARY_TREES = _projectkind.LIBRARY_ROOTS
LIBRARY_WORKER_PROFILE = "worker-lib"     # the library worker profile, where the worker-tool-profiles table is not mounted
# Where an unmatched task goes: the profile every room has been given since the panel could dispatch at all.
PROFILE_FALLBACK = "default"
# Never dispatched onto, whatever the project. `lite` carries no `task_tool_set` (a room asked to delegate to a sub-agent silently did
# nothing); `backend` is `default` without the browser, and every ServerKit application here also has a UI.
PROFILES_NEVER = ("lite", "backend")


def worker_table():
    """worker-tool-profiles.json (the worker profiles by stack, and the non-worker roles) as a dict; {} when absent or unreadable."""
    return _fs.read_json(_config.WORKER_TOOL_PROFILES, {}, dict)


ALWAYS_TOOLS = ("terminal", "file_editor")     # a trim never takes the two tools every room works with


def room_profile(name):
    """`TOOL_PROFILES[name]` (`full` for an unknown name) with the host's measured trims from `rooms.<name>` of worker-tool-profiles.json:
    `drop_tools` and `drop_mcp` leave a tool set or an MCP server out, `serverkit` lists the only ServerKit tools the room is shown, `proxy_serverkit`
    is the shorter list shown instead when the live serverkit-mcp offers find_tool/call_tool (`serverkit_proxy_listed`): the rest sit behind them.
    No entry, no change - a fresh host gets the unmodified profile."""
    base = TOOL_PROFILES.get(name) or TOOL_PROFILES["full"]
    trim = ((worker_table().get("rooms") or {}).get(name if name in TOOL_PROFILES else "full") or {})
    if not isinstance(trim, dict) or not trim:
        return base
    drop_tools, drop_mcp = set(trim.get("drop_tools") or ()) - set(ALWAYS_TOOLS), set(trim.get("drop_mcp") or ())
    out = dict(base, tools=[t for t in base["tools"] if t not in drop_tools], mcp=[m for m in base["mcp"] if m not in drop_mcp])
    if trim.get("serverkit"):
        out["serverkit"] = [str(t) for t in trim["serverkit"]]
    if isinstance(trim.get("proxy_serverkit"), list) and trim["proxy_serverkit"]:
        out["proxy_serverkit"] = [str(t) for t in trim["proxy_serverkit"]]
    return out


PROXY_PROBE_TIMEOUT = 3.0       # seconds: a server that cannot list its tools in three seconds is not asked again for PROXY_PROBE_TTL
PROXY_PROBE_TTL = 120


def serverkit_proxy_listed(url, names):
    """Whether the serverkit-mcp behind `url` lists `find_tool` for `?tools=<names>&proxy=1`. The listing is asked, not assumed: serverkit-mcp
    is baked into its image (a restart does not update it) and an older one ignores `proxy=1`, so a room given the short list would have lost the
    tools it leaves out with no way to reach them. Kept for PROXY_PROBE_TTL; an answer that is no, an error and a timeout are all `False`."""
    probe = narrow_serverkit_url(url, names, True)

    def ask():
        try:
            r = requests.post(probe, data=json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/list"}), timeout=PROXY_PROBE_TIMEOUT,
                              headers={"Content-Type": "application/json", "Accept": "application/json, text/event-stream"})
            lines = [ln[5:].strip() for ln in str(r.text or "").splitlines() if ln.startswith("data:")] or [str(r.text or "")]
            return any("find_tool" in [t.get("name") for t in ((json.loads(ln).get("result") or {}).get("tools") or [])] for ln in lines if ln)
        except Exception:                                         # noqa: BLE001 - unreachable, not JSON, no result: no proxy
            return False
    return bool(_common.cached("sk-proxy:" + probe, PROXY_PROBE_TTL, ask))


def narrow_serverkit_url(url, names, proxy=False):
    """`url` with its `tools=` query set to `names` - serverkit-mcp then lists only those tools (a call by name still works). `proxy` adds
    `proxy=1`: the server then lists find_tool/call_tool too, the way to the tools left out (rig-canvas-2026-10-06-tools-on-demand)."""
    parts = urllib.parse.urlsplit(str(url or ""))
    query = [(k, v) for k, v in urllib.parse.parse_qsl(parts.query, keep_blank_values=True) if k != "tools"]
    query = [(k, v) for k, v in query if k != "proxy"]
    query.append(("tools", ",".join(names)))
    if proxy:
        query.append(("proxy", "1"))
    return urllib.parse.urlunsplit(parts._replace(query=urllib.parse.urlencode(query, safe=",")))


def _canvas_profile(table, kind, key):
    return str((((table or {}).get(kind) or {}).get(key) or {}).get("canvas_profile") or "")


def profile_for(role, project="", meta=None, predecessor="", shape=(), served=(), table=None):
    """(canvas agent profile name, why): the one choice of an agent profile for a room. Pure but for the table's file.

    "" means the room is built from the global settings (a chat a person talks to, an heir of one). Roles:
      * `reviewer`, `resolver` - the role profiles of the table's `roles` section.
      * `heir` (heirs, clean rounds, fix and findings rooms) - its predecessor's own worker profile (`predecessor`, the `agentprofile`
        tag); a task room of a library tree, whatever its tag, the library worker profile (2026-10-06: 13 of 14 pie-js rooms were
        heirs that copied `default` and paid 40-43k tokens before their first step); anything else keeps the settings.
      * `task` (the panel's room) - the task file's own `tools:` when it names a worker profile, a library tree's `lib`, a PHP application
        ServerKit serves `app`; `default` for what the project asked to be served (`.rig/deploy`, `shape`) or ServerKit serves (`served`);
        `frontend` for a library otherwise; `default` for the rest.
    `shape` and `served` are what `project-shapes` published for the project. No rule here names a project or a model."""
    table = table if table is not None else worker_table()
    if role in ("reviewer", "resolver"):
        return (_canvas_profile(table, "roles", role) or (REVIEWER_PROFILE if role == "reviewer" else RESOLVER_PROFILE)), "the %s role" % role
    if role == "chat":
        return "", "a room a person talks to is built from the settings"
    workers = (table or {}).get("profiles") or {}
    name = str(project or "").strip().strip("/")
    library = any(name.startswith(tree) for tree in LIBRARY_TREES)
    if role == "heir":
        kept = str(predecessor or "").strip()
        if kept.startswith("worker-"):
            return kept, "its predecessor's worker profile"
        if not (meta or {}).get("task", True):
            return "", "the heir of a room a person talked to keeps the settings"
        if library:
            return _canvas_profile(table, "profiles", "lib") or LIBRARY_WORKER_PROFILE, "a library under %s" % name.split("/", 1)[0]
        if kept and kept not in ROLE_PROFILES:
            return kept, "its predecessor's profile"
        # No profile on the predecessor: chosen for like the panel's own room below, never the settings.
    asked = str((meta or {}).get("tools") or "").strip()
    if asked and asked in workers and _canvas_profile(table, "profiles", asked):
        return _canvas_profile(table, "profiles", asked), "the task file asks for `tools: %s`" % asked
    # Auto-select lighter profile for mechanical tasks (language-agnostic: based on metadata, not title text)
    if not asked:
        severity = str((meta or {}).get("severity") or "").strip().lower()
        estimate = (meta or {}).get("estimate_h")
        try:
            estimate = float(estimate) if estimate is not None else 2.0
        except (ValueError, TypeError):
            estimate = 2.0
        files = (meta or {}).get("files") or (meta or {}).get("new_files") or ""
        file_count = len([f for f in str(files).split() if f.strip()]) if files else 0
        if severity == "minor" and estimate <= 1.0 and file_count <= 3 and _canvas_profile(table, "profiles", "dev"):
            return _canvas_profile(table, "profiles", "dev"), "mechanical task (minor, <=1h, <=3 files): dev profile"
        if (severity in ("critical", "major") or estimate > 4.0 or file_count > 10) and _canvas_profile(table, "profiles", "full"):
            return _canvas_profile(table, "profiles", "full"), "complex task (major/critical, >4h, or >10 files): full profile"
    # A task file that asks for a name that is no worker profile (`tools: default`) keeps the old full profile on purpose: no worker-profile rule
    # below it may move the room off what it asked for.
    if not asked:
        if library and _canvas_profile(table, "profiles", "lib"):
            return _canvas_profile(table, "profiles", "lib"), "a library under %s" % name.split("/", 1)[0]
        if "php" in set(shape or ()) and served and _canvas_profile(table, "profiles", "app"):
            return _canvas_profile(table, "profiles", "app"), "a PHP application ServerKit serves (%s)" % ", ".join(served)
    if "deploy" in set(shape or ()):
        return PROFILE_FALLBACK, "it carries a `.rig/deploy` declaration, so it asked for serverkit itself - shape %s" % ",".join(sorted(shape))
    if served:
        return PROFILE_FALLBACK, "ServerKit serves it (%s) - it needs serverkit and the browser both" % ", ".join(served)
    if library:
        return "frontend", "no ServerKit application exists for it, so serverkit is dead weight"
    return PROFILE_FALLBACK, "no rule matches, so it gets the profile every room used to get"


def resolve_agent_profile(name, fresh=True):
    """(profile id, name, why) for a profile name `profile_for` chose, degrading one step at a time rather than refusing: a name the canvas
    does not offer becomes `PROFILE_FALLBACK`, a fallback it does not offer either becomes the canvas's active profile, and only a canvas
    that names none is ("", "", why)."""
    offered, active = agent_profiles(fresh)
    if not offered and not active:
        return "", "", "the canvas would not say which agent profiles exist"
    want = PROFILE_FALLBACK if name in PROFILES_NEVER else name
    if offered.get(want):
        return offered[want], want, ""
    if offered.get(PROFILE_FALLBACK):
        return offered[PROFILE_FALLBACK], PROFILE_FALLBACK, "the canvas offers no %r profile, so this falls back to %r" % (want, PROFILE_FALLBACK)
    if active:
        named = ([n for n, ident in offered.items() if ident == active] or [active[:8]])[0]
        return active, named, "the canvas offers neither %r nor %r - this is its active profile" % (want, PROFILE_FALLBACK)
    return "", "", "the canvas names no agent profile at all (%d offered)" % len(offered)


def heir_profile(cid):
    """The profile name for the heir of room `cid`, read from its tags (`agentprofile`; `project`, else the first of `projects` - an heir carries
    only the latter; and whether it was a task room: a `task`, `agentprofile` or `source` tag). "" only for the heir of a room a person talked
    to; None when the room cannot be read, which is a refusal and never the settings. The choice is `profile_for("heir", ...)`."""
    try:
        tags = (_canvas.oh_get("/conversations/" + str(cid)) or {}).get("tags") or {}
    except Exception:                                             # noqa: BLE001
        return None
    project = tags.get("project") or str(tags.get("projects") or "").split(",")[0]
    # A room that asked for a tool set (`need_tools_v1`) was handed over to the profile that has it: its heirs keep it, the library rule
    # below would otherwise take them back to the set the room found too small. Never out of the library guard, though: a library task's
    # heir keeps an upgraded profile only when its ServerKit entry carries the `lib` guard (`needtools.lib_guarded`).
    upgraded = str((((_records.recall_goal(cid) or {}).get(_needtools.USED_KEY)) or {}).get("profile") or "")
    if upgraded:
        table = worker_table()
        if not str(project or "").strip().strip("/").startswith(LIBRARY_TREES) or _needtools.lib_guarded(table, upgraded):
            return upgraded
        return _canvas_profile(table, "profiles", "lib") or LIBRARY_WORKER_PROFILE      # a record that names an unguarded profile for a library task
    worker = bool(tags.get("task") or tags.get("agentprofile") or tags.get("source"))
    return profile_for("heir", project, {"task": worker}, tags.get("agentprofile") or "")[0]


def chat_room(profile_id, tools_profile, no_topic, lineage=None):
    """Whether a new room is one a person talks to in Telegram: only those get the outbox hint and the ask
    tool. A profile-built room, a reviewer, a room with no topic and any room of a panel task's lineage are not."""
    if profile_id or tools_profile == "review" or no_topic:
        return False
    return not _room.is_panel_room(lineage)


def sdk_llm_patience(lane="", timeout=None):
    """The retry and timeout fields every LLM body the rig sends to the canvas carries: the SDK client rides out a gateway restart (6 attempts, 114 s of waits)
    without stacking a second chain on the gateway's own fallbacks (`_config.SDK_LLM_RETRIES` / `SDK_LLM_TIMEOUT`). A
    `switch_llm` body that leaves them out builds an LLM from the image defaults (5 retries, waits of 8-64 s). The `strong` rung
    (`lane`) waits longer: its timeout comes from that lane's measured latency (`gateway.lane_timeout`), not from a constant."""
    return {"num_retries": _config.SDK_LLM_RETRIES, "timeout": timeout or (_gateway.lane_timeout(lane) if lane else _config.SDK_LLM_TIMEOUT),
            "retry_min_wait": _config.SDK_LLM_RETRY_MIN_WAIT,
            "retry_max_wait": max(_config.SDK_LLM_RETRY_MAX_WAIT, _config.SDK_LLM_RETRY_MIN_WAIT),
            "retry_multiplier": _config.SDK_LLM_RETRY_MULTIPLIER}


def profile_room_llm(cid, tier="", task="", project=""):
    """Put a profile-built room on its lane, with the rig's spend headers, before its first model call: `provision_room` with no key
    of its own to mint (the room's own kept key when the panel kept one, else the shared key)."""
    return provision_room(cid, tier, task, project)


# Words that mean the task will end up looking at a rendered page.
_VISUAL_WORDS = ("сторінк", "верстк", "переклад", "скриншот", "screenshot", "візуальн", "browser",
                 "браузер", "вигляд", "стил", "css", "e2e", "playwright")


def _profile_for(chat_id, target, thread, text=""):
    """An explicit /tools choice, else the narrowest set the projects and the task actually need."""
    chosen = (_records.binding_tools(_text.bkey(chat_id, target))
              if _records.chat_binding_exists(_text.bkey(chat_id, target))
              else _records.binding_tools(_text.bkey(chat_id, thread)))
    if chosen:
        return chosen
    names = (_records.binding_projects(_text.bkey(chat_id, target))
             or _records.binding_projects(_text.bkey(chat_id, thread)) or [])
    picked = pick_profile(names, text)
    _common.log("tools: picked %s for the composition %s" % (picked, names or "(no projects)"))
    return picked


def pick_profile(names, text=""):
    """The narrowest tool set that still fits the work.

    Narrower is not a saving for its own sake: every schema travels with every request for the whole
    conversation, and the ones that never get called still push the instructions further from the model.
    """
    low = (text or "").lower()
    if any(word in low for word in _VISUAL_WORDS):
        return "full"
    shape = _canvas.project_shape(names)
    # A project that declares `.rig/deploy` is meant to be served, whatever its files are made of,
    # and a served project needs the tools that start it and run its tests. `frontend` is the only
    # profile here that drops `serverkit` (~1043 tokens a request), so this is the only branch the
    # declaration has to cross - and it crosses it into `dev+browser`, not `full`: the page tools
    # are what a served front end needs, the rest of `full` is not.
    if "deploy" in shape and "dev+browser" in TOOL_PROFILES:
        return "dev+browser"
    if "js" in shape and "php" not in shape:
        return "frontend" if "frontend" in TOOL_PROFILES else "full"
    # A project with both halves will eventually be asked about a page: the browser belongs in the toolbox from
    # the start, not after the agent has been told to look and had nothing to look with.
    if {"php", "js"} <= shape and "dev+browser" in TOOL_PROFILES:
        return "dev+browser"
    if shape:
        return "dev"
    return "full"


def canvas_agent_definitions():
    """RETIRED - our sub-agents as AgentDefinition records. No longer sent with room creation.

    The original reason ("nothing can be mounted into the Canvas container") stopped being true:
    /root/.openhands-canvas is mounted as /home/openhands/.openhands, which is exactly where the
    SDK loader looks for `agents/*.md`. Definitions live there now and POST /api/sub-agents serves
    them. Kept for reference only; nothing calls it.
    """
    defs = []
    try:
        names = sorted(os.listdir(_config.SUBAGENTS_DIR))
    except OSError:
        return defs
    for fname in names:
        if not fname.endswith(".md"):
            continue
        try:
            text = open(os.path.join(_config.SUBAGENTS_DIR, fname), encoding="utf-8").read()
        except OSError:
            continue
        head, body = _text._split_frontmatter(text)
        meta = _text._parse_frontmatter(head)
        name = (meta.get("name") or fname[:-3]).strip()
        # `model:` is an LLM *profile* name (LLMProfileStore), not a gateway model id. The profile
        # is what holds "litellm_proxy/<alias>". Prefixing here produced "litellm_proxy/bulk",
        # which no profile store can ever contain - measured live on room 902c23b8.
        model = (meta.get("model") or "inherit").strip()
        tools = meta.get("tools")
        if isinstance(tools, str):
            tools = [t.strip() for t in tools.split(",") if t.strip()]
        entry = {
            "name": name,
            "description": (meta.get("description") or "").strip(),
            "model": model or "inherit",
            "system_prompt": body.strip(),
            "level": "user",
            "source": os.path.join(_config.SUBAGENTS_DIR, fname),
        }
        if tools:
            entry["tools"] = tools
        defs.append(entry)
    return defs


def starting_instruction():
    """The operator's standing instruction (panel Settings tab, "dispatch"), or "" when none is set.

    Read per call, the same reason `canvas_hooks` above is: an edit in the panel should reach the next
    room this process creates, not the next restart of this container. It is the registry's own value,
    which `review-server`'s dispatch reads too.
    """
    return _settings.get("starting_instruction").strip()


def canvas_agent_settings(tools_profile=None, projects_for_profile=None, room="", task="", project=""):
    """The configured agent settings, with the LLM key as an encrypted token.

    Fetched with X-Expose-Secrets: encrypted so the key travels as a Fernet token the server decrypts
    itself — the plaintext never passes through this process. Without tools the conversation starts
    with nothing to execute, so the exec set is merged in.
    """
    r = _canvas.request("get", "/settings", timeout=40, headers={"X-Expose-Secrets": "encrypted"})
    r.raise_for_status()
    s = dict((r.json() or {}).get("agent_settings") or {})
    s.pop("schema_version", None)
    # agent_context.skills is a snapshot of skill *contents*, frozen whenever settings were last
    # saved. Sending it makes the conversation ignore the files on disk: edits to always-on rules
    # never arrived and ~3 100 B of superseded descriptions rode along on every request. Dropped, the
    # server loads the skills itself (load_user_skills / load_project_skills are on).
    ctx = dict(s.get("agent_context") or {})
    if ctx.pop("skills", None) is not None:
        s["agent_context"] = ctx
    # `current_datetime` is stored with the settings, so it is the moment they were saved, not now: a
    # conversation created today was being told it was yesterday morning. It only means anything if it is
    # rewritten per conversation.
    if "current_datetime" in ctx:
        ctx["current_datetime"] = datetime.utcnow().isoformat() + "Z"
        s["agent_context"] = ctx
    # The operator's standing instruction, appended - never replacing - whatever `system_message_suffix`
    # is already configured (the rig's own canonical clause, which `oh-suffix-patch.py` owns). Combined
    # only in this request's copy of `ctx`, never PATCHed back to Canvas's stored settings: that is what
    # keeps this from racing that script's own writes to the same field - each dispatch rebuilds the
    # combined string fresh from whatever is currently persisted, and neither side persists the other's
    # half.
    extra = starting_instruction()
    if extra:
        suffix = (ctx.get("system_message_suffix") or "").rstrip()
        ctx["system_message_suffix"] = (suffix + "\n\n" if suffix else "") + extra
        s["agent_context"] = ctx
    # Without an explicit profile we take the one that matches the mix of projects rather than the widest:
    # full drags every schema into each request, and pick_profile already chooses by what the project is made of.
    if not tools_profile:
        tools_profile = pick_profile(projects_for_profile or [])
        _common.log("tools: no profile given, taking %s from the project composition" % tools_profile)
    profile = room_profile(tools_profile)
    # replace rather than extend: the point is to leave out what this topic does not need
    s["tools"] = [{"name": n, "params": {}} for n in profile["tools"]]
    # The condenser's `max_tokens` counts the whole prompt, tool schemas and skills included, and the setting is
    # sized for a worker profile (15-18k before the first step, trigger 45k). A room built from the settings
    # starts at 40-43k, so 45k left 2-5k of working history and it condensed every 8-15 actions (measured
    # 2026-10-06, 13 pie-js rooms). It gets the difference back; `lite` carries two tools and does not need it.
    cond = dict(s.get("condenser") or {})
    if cond.get("max_tokens") and tools_profile != "lite":
        cond["max_tokens"] = int(cond["max_tokens"]) + FULL_PREFIX_EXTRA_TOKENS
        s["condenser"] = cond
    if "mcp_config" in s:
        wanted = {k: v for k, v in (s.get("mcp_config") or {}).items() if k in profile["mcp"]}
        alive, dead = {}, []
        for name, spec in wanted.items():
            if _canvas.mcp_alive(spec):
                if name == "serverkit" and isinstance(spec, dict) and spec.get("url") and (profile.get("serverkit") or profile.get("proxy_serverkit")):
                    names, proxy = profile.get("serverkit"), False
                    # The short list is for a serverkit-mcp that has the proxy: the live listing says so, else the long list stands (or no list at all).
                    if profile.get("proxy_serverkit"):
                        if serverkit_proxy_listed(spec["url"], profile["proxy_serverkit"]):
                            names, proxy = profile["proxy_serverkit"], True
                        else:
                            _common.log("tools: serverkit-mcp lists no find_tool - the room keeps the long ServerKit list")
                    if names:
                        spec = dict(spec, url=narrow_serverkit_url(spec["url"], names, proxy))
                alive[name] = spec
            else:
                dead.append(name)
        if dead:
            _common.log("mcp: %s does not answer - creating the conversation without it" % ", ".join(dead))
        s["mcp_config"] = alive
    # A room the bridge creates cannot be given a key here: `/key/generate` is a management route
    # and the key that can call it stays off this host. What it can be given is its own name, and
    # that is enough for the acceptance line, which asks for a key *or* metadata naming the task.
    #
    # The room's uuid is passed in rather than read back after the create, because there is no
    # 'after' that is early enough: `initial_message.run` is True, so the room's first model call
    # happens inside the create request that these headers are part of. `start_conversation`
    # chooses the uuid and hands it to the server as `conversation_id`, so it is known here.
    if isinstance(s.get("llm"), dict):
        s["llm"] = dict(s["llm"], **sdk_llm_patience(_ladder.base_lane(str(s["llm"].get("model") or ""))))
        s["llm"]["extra_headers"] = dict(s["llm"].get("extra_headers") or {},
                                         **_gateway.spend_metadata(CALLER_ROOM, room=room,
                                                          task=task, project=project))
    return s


def canvas_hooks():
    """The pre_tool_use guard, or None when no file is mounted.

    Read per call rather than cached: editing the file should take effect on the next conversation,
    not on the next restart of this process.
    """
    try:
        with open(_config.HOOKS_PATH, encoding="utf-8") as f:
            cfg = json.load(f)
    except (OSError, ValueError):
        return None
    return cfg or None


def canvas_working_dir(projects):
    """Where a new conversation should start: the bound project, or the projects root."""
    first = (projects or [None])[0]
    return _config.CANVAS_PROJECT_ROOT + ("/" + first if first else "")


def push_secrets(cid):
    """Give a fresh conversation the automation key, in its own request.

    Not in the create body: `secrets_encrypted` there applies to every secret in the request, and the llm
    api_key travels encrypted, so a plaintext addition cannot share that envelope.
    """
    secrets = canvas_secrets()
    if not secrets:
        return
    try:
        _canvas.oh_post("/conversations/%s/secrets" % cid, {"secrets": secrets})
    except Exception as e:
        _common.log("secrets:", str(e)[:140])


def canvas_secrets():
    """Secrets a conversation should be able to read from its environment.

    The automation service authenticates with the same key the bridge uses, and the agent needs it as an
    environment variable — a secret listed in settings is not injected anywhere by itself.
    """
    key = _backend.oh_key()
    if not key:
        return {}
    return {"AUTOMATION_API_KEY": {"kind": "StaticSecret", "value": key}}


def mcp_tools_missing(cid):
    """MCP servers that were configured but contributed no tools to this conversation.

    Read from the SystemPromptEvent rather than by asking the MCP server: what matters is what the agent was
    given, not what the server would answer now. The two differ exactly in the case worth catching.
    """
    configured = set((settings_mcp_servers() or {}).keys())
    if not configured:
        return []
    for event in _canvas.fetch_events(cid, limit=30) or []:
        if str(event.get("kind")) != "SystemPromptEvent":
            continue
        blob = json.dumps(event, ensure_ascii=False)
        names = {part.split('"')[0] for part in blob.split('"name": "')[1:]}
        return sorted(server for server in configured
                      if not any(n.startswith(server + "_") for n in names))
    return []


def settings_mcp_servers():
    """The MCP servers enabled in settings — the list a conversation is expected to end up with."""
    settings = _canvas.oh_get("/settings") or {}
    config = ((settings.get("agent_settings") or {}).get("mcp_config")
              or settings.get("mcp_config") or {})
    return {name: spec for name, spec in config.items()
            if not isinstance(spec, dict) or spec.get("enabled", True)}


def queue_task(text, title, projects, tier, why, task=""):
    """A deferred task: the project is busy with another one. The queue is a file, and the goal watchdog works through it.

    One entry per task (`task`, else the same text): a task refused again on every pass would otherwise add a copy each time - 38 copies
    of one stage task in a week - and each copy later started a room of its own. The entry already there stays. Only a NEW task is
    queued: a room that continues another is refused instead (`start_conversation`)."""
    try:
        folder = os.path.join(_config.SNAP_DIR, "queue")
        for old, row in _fs.iter_json(folder):
            if sorted(row.get("projects") or []) == sorted(projects or []) and (
                    row.get("task") == task if task else (not row.get("task") and row.get("text") == text)):
                _common.log("queue:", "%s is already queued" % (title or task or "task"))
                return os.path.join(folder, old + ".json")
        stamp = int(time.time() * 1000)
        while os.path.exists(os.path.join(folder, "%d.json" % stamp)):          # two entries in one millisecond are two files
            stamp += 1
        name = os.path.join(folder, "%d.json" % stamp)
        _fs.write_json(name, {"text": text, "title": title, "projects": list(projects or []), "task": task,
                              "tier": tier, "why": why, "queued": time.time()}, ensure_ascii=False)
        _common.log("queue:", "%s deferred: %s" % (title or "task", why))
        return name
    except Exception as e:                                        # noqa: BLE001
        _common.log("queue:", str(e)[:120])
        return None


def projects_taken(projects):
    """Which of the projects are already behind somebody alive. An empty list means "free".

    A stale claim does not count as busy: `claim_stale` releases it only on a particular 404, because a claim
    dropped by an API error would let a second agent into the project — the same breakage from the other side.
    """
    busy = []
    for project in projects or []:
        holder, _when = _git.claim_of(project)
        if not holder:
            continue
        if _git.claim_stale(holder):
            continue
        busy.append((project, holder[:8]))
    return busy


# ---------------------------------------------------------------------------------------------------- the one room builder
#
# rig-core-2026-10-07-every-flow-has-one-builder. Two builders used to make a create request - this module's for the bridge's rooms
# (Telegram, the queue, heirs, fix rounds, findings, reviewers, resolvers) and the panel's own for the button and rig-autodispatch -
# and they disagreed on the profile, the standing instruction, the lane, the key, the spend header, the working directory, the step
# limit and the goal. Now a room is a `RoomSpec` (what it is made of, decided once) and `create_room` (the one place a create body is
# built and sent). The panel keeps its own shell around it - admission, preflight, its worktree sweep, its guard read-back, its brief -
# and hands those in; it does not build a body.
CALLER_ROOM = "room"                      # the `caller` of every spend row of a room, whoever created it


class _PerThread:
    """A one-slot cell (`cell[0]`, read and written like the one-item list it replaces) that each thread has for itself: the bridge starts rooms from several
    threads, and a refusal one thread set must not be read as another's answer."""

    def __init__(self, empty=""):
        self._empty = empty
        self._local = threading.local()

    def __getitem__(self, index):
        if index != 0:
            raise IndexError(index)
        return getattr(self._local, "value", self._empty)

    def __setitem__(self, index, value):
        if index != 0:
            raise IndexError(index)
        self._local.value = value


NO_PLACE = _PerThread()      # why the last room start (of THIS thread) was refused for lack of a place (lanes busy, project limit); "" when it was not: a caller that
                     # wants to retry later reads it - a refusal by rule is final, "no place now" is not (`review.start.start_reviewer`)
KEY_REFUSED = _PerThread()   # why the last `start_conversation` of THIS thread started nothing for want of a room key (the panel did not mint one, now or a moment ago); "" when it
                     # did not: a caller tells that passing state from a failure (`handover._hand_over`). Reset at every `start_conversation`.
MINT_REFUSED_CACHE = "room-key-mint-refused"      # the `common.diskcache` name of the panel's last refused mint (`mint_refused_recently`)


def note_mint_refused(why):
    """The panel did not mint a room key (`RoomRefused`, kind `key`): kept `waits.KEY_MINT_RETRY_S` for every process of the host (goal-watch is a process
    per room per pass), so a start that must have a key is refused before its canvas create until then (`mint_refused_recently`). Never raises."""
    try:
        _diskcache.keep(MINT_REFUSED_CACHE, {"at": time.time(), "why": str(why or "the panel did not mint one")[:200]})
    except Exception:                                             # noqa: BLE001 - the next start asks the panel again
        pass


def note_mint_answered():
    """The panel minted a room key: whatever refusal is kept is over. Never raises."""
    try:
        if mint_refused_recently():
            _diskcache.keep(MINT_REFUSED_CACHE, {})
    except Exception:                                             # noqa: BLE001
        pass


def mint_refused_recently():
    """Why the panel refused the last room key, while that is younger than `waits.KEY_MINT_RETRY_S`; "" otherwise. Never raises."""
    try:
        got = _diskcache.disk_cached(MINT_REFUSED_CACHE, _waits.KEY_MINT_RETRY_S, lambda: None)
    except Exception:                                             # noqa: BLE001 - nothing kept: ask
        return ""
    return str(got.get("why") or "") if isinstance(got, dict) else ""


def key_from_rung(lane):
    """Whether a room on `lane` spends on the ladder's own last-chance key (by room) rather than a key the panel mints for it."""
    return bool(lane) and _ladder.base_lane(lane) == _ladder.LAST_CHANCE_LANE


class RoomNotBuilt(RuntimeError):
    """No room was created: its agent profile could not be determined (`create_room`). Nothing exists on the canvas to drop."""


class RoomRefused(RuntimeError):
    """A room was created and must not run (its guard did not land, its key could not be minted): `cid` is the room to drop."""
    def __init__(self, cid, why, kind="", transient=False):
        RuntimeError.__init__(self, why)
        self.transient = bool(transient)         # a mint that only TIMED OUT: a transient, not a refusal - it is not remembered host-wide (`note_mint_refused`)
        self.cid, self.why, self.kind = cid, why, kind       # kind: "guard" (no pre_tool_use guard landed) or "key" (no key could be minted)


class RoomSpec:
    """Everything one room is created with. Built by `room_spec`; read by `create_body` and `create_room`."""
    def __init__(self, **fields):
        self.__dict__.update(fields)
    @property
    def project(self):
        return (self.projects or [""])[0]


def task_of_room(cid, row=None):
    """The task file's slug a room works - stable across its heirs, fix rounds and reviewers, so one task's spend rows carry one name: the
    goal record's `task`, else that of the room it continues (`roomtask.of_room`: an heir's own record can lack it), else the room's own
    `task` tag, else "" (a room with no task file is named by its title; a tag that could not be read names none here either - the run budget asks
    `admission.room_task_subject`, which tells the two apart)."""
    return _roomtask.room_task_or_tag(cid, row) or ""


def key_state(created):
    """What a created room's `keyed` tag and record field say: the alias of its own gateway key, else why it has none."""
    created = created if isinstance(created, dict) else {}
    return str(created.get("keyed") or ("no: " + str(created.get("key_why") or "no key was minted for this room")))[:256]


def room_keyed_fields(room_task, created):
    """The record fields `start_conversation` writes on a room it created: a TASK room (its own task or the one it serves) gets its task and `keyed`
    (`key_state`: its key's alias, or `no: why`) - the run budget's ledger tells a real mint failure from a room nobody wrote the key for; a room of no task
    (an owner's chat, never a run's money) gets `keyed` only when it really got a key of its own - never a `no: ...` it was never meant to avoid (the
    dashboard shows the tag). A room of no task whose mint failed gets the refusal in a field that is no tag (`ladder.KEY_REFUSED`): given a task later (its
    branch name, `handover.backfill_task_from_branch`), it is keyless to the ledger, never read by an alias its key was never minted under. Every room gets
    `ladder.KEY_STAMP`: it was made by a rig that writes one of the two, so no alias is ever derived for it (`budget._with_keys`)."""
    stamp = {_ladder.KEY_STAMP: _ladder.KEY_STAMP_VERSION}
    if room_task:
        return dict(stamp, task=room_task, keyed=key_state(created))
    if isinstance(created, dict) and created.get("keyed"):
        return dict(stamp, keyed=key_state(created))
    return dict(stamp, **{_ladder.KEY_REFUSED: key_state(created)})


def key_required_for(room_task, by_person=False):
    """Whether a room the bridge makes must get a gateway key of its own or not start (`RoomSpec.key_required`): a TASK room of the rig's own while a run
    budget is configured (`admission.budget_configured`). A room of no task and a person's own start are no run's money (owner rule); with no budget
    nothing is required (I10). Never raises."""
    try:
        return bool(room_task) and not by_person and _admission.budget_configured()
    except Exception:                                             # noqa: BLE001 - not known to be configured: today's behaviour
        return False


def delete_created_room(cid):
    """Stop, pause and delete a room this process just created and must not keep (a lost claim race, a refused key). True when the canvas confirmed the
    DELETE (a 2xx, or a 404: no such room), False when it did not answer so. Never raises."""
    for path in ("/conversations/%s/goal/stop", "/conversations/%s/pause"):
        try:
            _canvas.oh_post(path % cid, {})
        except Exception:                                         # noqa: BLE001
            pass
    try:
        answer = _canvas.request("delete", "/conversations/" + str(cid), timeout=30)
        status = int(getattr(answer, "status_code", 0) or 0)
        return 200 <= status < 300 or status == 404
    except Exception:                                             # noqa: BLE001
        return False


def drop_unstarted_room(cid, why=""):
    """Remove a room `create_room` made and refused before its first model call (no key could be minted): delete it on the canvas (`delete_created_room`)
    and - only once the canvas confirmed the delete - discard the record written for it before the create: a room that never ran is no room of any run.
    A room the canvas may still have keeps its record, marked closed (`closed`, `closed_at`, `unstarted`: why), so nothing resumes it and the ledger
    still sees it. Both under the record's lock (`records.goal_lock`). Never raises."""
    gone = delete_created_room(cid)
    try:
        if gone:
            _records.discard_unstarted_goal(cid)
        else:
            _records.close_unstarted_goal(cid, why or "no key could be minted for this room, so it was not started")
            _common.log("room:", "%s: the canvas did not confirm the delete of a room that never ran - its record is kept, closed" % str(cid)[:8])
    except Exception as e:                                        # noqa: BLE001
        _common.log("room:", "%s: the record of a room that never ran was not %s: %s" % (str(cid)[:8], "discarded" if gone else "closed", str(e)[:100]))


def room_iterations(role):
    """The step limit of a room of this role (None: the server's own): one rule per role, from the rig's configuration."""
    return {"reviewer": _config.REVIEW_ITERATIONS, "resolver": _config.CONFLICT_ITERATIONS, "task": _config.TASK_ITERATIONS}.get(role)


def room_spec(role, text, projects=None, title=None, task="", parent=None, inherit_from=None, of=None, work_dir=None,
              agent_profile=None, profile_id="", tools_profile=None, lane=None, max_iterations=None, extra_tools=None,
              no_topic=False, native_tree=None, tags=None, hook_config=None, key=True, key_required=False,
              profile_meta=None, shape=(), served=(), room_cid=None):
    """The spec of one room. `role` is `task` (the panel's room), `heir` (a handover heir, a clean round, a fix round, a findings
    room), `reviewer`, `resolver` or `chat` (a room a person talks to). From it, decided here and nowhere else: the agent profile
    (`profile_for`, unless a name is given), the lane (`lane`, else the predecessor's for an heir: `ladder.heir_lane`), the step limit
    (`room_iterations`), the task name its spend rows carry (the task file's slug, else the title), the working directory, and whether
    it gets a gateway key of its own. `text` is the brief, written by the caller; `shape`/`served` are what `project-shapes`
    published for the task's project."""
    import uuid
    projects = list(projects or [])
    if agent_profile is None:
        if role == "heir":
            agent_profile = heir_profile(inherit_from or parent) if (inherit_from or parent) else profile_for("heir", projects[0] if projects else "")[0]
        else:
            agent_profile = profile_for(role, projects[0] if projects else "", profile_meta, shape=shape, served=served)[0]
    # The settings carry the admin `serverkit` set: only a room a person talks to (or the heir of one) may be built from them.
    settings_ok = agent_profile == "" and role in ("chat", "heir")
    if lane is None:
        lane = ""
        if role == "heir" and inherit_from:
            rows = _gateway.litellm_tiers()
            lane = _ladder.heir_lane(_room.conversation_model(inherit_from), {str(r.get("alias") or "") for r in rows} if rows else None,
                                     {str(r.get("alias") or "") for r in rows if r.get("costs")}, text)
    if native_tree is None:
        native_tree = bool(_config.NATIVE_WORKTREE and projects and not parent and not work_dir)
    return RoomSpec(
        role=role, text=text, title=title or "", projects=projects, parent=parent, inherit_from=inherit_from, of=of,
        task=str(task or re.sub(r"\s+", " ", str(title or text or "")).strip()[:60]),
        working_dir=work_dir or canvas_working_dir(projects), agent_profile=str(agent_profile or ""), profile_id=profile_id, settings_ok=settings_ok,
        tools_profile=tools_profile, lane=_ladder.base_lane(lane) if lane else "", iterations=max_iterations or room_iterations(role),
        extra_tools=list(extra_tools or []), no_topic=no_topic, native_tree=bool(native_tree), tags=dict(tags or {}),
        hook_config=hook_config, key=key, key_required=key_required, room_cid=room_cid or str(uuid.uuid4()))


def create_body(spec, profile_id, hooks, settings=None):
    """The one conversation-create body. A room built from an agent profile (`profile_id`) carries the standing instruction in
    `agent_launch_additions` next to `agent_profile_id` - the canvas accepts both together; it refuses `agent_settings` with the profile,
    so a room with no profile carries the settings (`settings`, built by `canvas_agent_settings`) instead."""
    body = {
        "workspace": {"kind": "LocalWorkspace",
                      # A child must have the same directory as the parent - the API requires it. Without a parent the directory
                      # comes from above: for a review that is the tree of the task it reads.
                      "working_dir": spec.working_dir},
        "confirmation_policy": {"kind": "NeverConfirm"},
        # The server makes a tree per conversation: the branch, the directory and the hint to the agent are its work.
        "worktree": bool(spec.native_tree),
        # Hanging is caught by the SDK (repeated action-observation, action-error, monologue, context errors).
        "stuck_detection": True,
        # a title we chose is not improved by having it rewritten in English
        "autotitle": not bool(spec.title),
        "initial_message": {"role": "user", "content": [{"type": "text", "text": spec.text}], "run": True},
    }
    if profile_id:
        # The profile carries tools, skills, MCP and suffix; the canvas refuses it together with `agent_settings`.
        body["agent_profile_id"] = profile_id
        extra = starting_instruction()
        if extra:
            body["agent_launch_additions"] = {"system_message_suffix_append": extra[:32000]}
        # `agentprofile` is the witness the choice is provable by, readable from the room itself. One word, no underscore: the
        # canvas's own tag rule (`agent_profile` is a 422).
        body["tags"] = dict(spec.tags, agentprofile=spec.agent_profile)
        if _room.is_panel_room(spec.inherit_from or spec.parent):
            body["tags"]["lineage"] = "panel"
    else:
        body["agent_settings"] = settings
        body["secrets_encrypted"] = True
    # asking through a tool beats parsing the question out of prose - in a room a person talks to; a profile-built room (a reviewer, a
    # resolver, a panel task's heir) has nobody to answer it
    body["client_tools"] = ([] if profile_id else [ASK_TOOL_SPEC]) + list(spec.extra_tools)
    # A worker room gets the outcome tool; a reviewer or a resolver does not: `submit_review_v6` and `submit_conflict_resolution_v1` are
    # already their way of saying the same kind of thing.
    if spec.tools_profile != "review" and spec.agent_profile not in ROLE_PROFILES:
        body["client_tools"] = body["client_tools"] + [_outcome.OUTCOME_TOOL_SPEC]
        # A tool set the room was not built with is asked for, not wished for (rig-canvas-2026-10-06-tools-on-demand): offered only to the
        # profiles the table names, and only when the table defines sets at all.
        # Not to the heir of a room that already used its one upgrade (a ceiling heir, a clean round): `tools_upgrade` is on its predecessor's record.
        upgraded = bool(spec.inherit_from and (_records.recall_goal(spec.inherit_from) or {}).get(_needtools.USED_KEY))
        if _needtools.offered(worker_table(), spec.agent_profile, upgraded):
            body["client_tools"] = body["client_tools"] + [_needtools.NEED_TOOLS_SPEC]
    # With a native tree the assignment goes separately: the agent must not start while the branch stands on `origin/<default>`. A
    # profile-built room is created idle too: its LLM gets the rig's spend headers, lane and key before its first call.
    if spec.native_tree or profile_id:
        body.pop("initial_message", None)
    # The id is chosen in advance: the tree is named after it, and the room's own spend headers are written with it.
    body["conversation_id"] = spec.room_cid
    if spec.parent:
        body["parent_conversation_id"] = str(spec.parent)
    # refuses git writes before they run; the instruction alone has been forgotten mid-task
    body["hook_config"] = hooks
    body["observability_span_name"] = _canvas.span_name(spec.project or "no-project")
    body["observability_tags"] = [t for t in ([("project:%s" % p) for p in spec.projects]
                                              + [("tier:%s" % spec.lane) if spec.lane else None,
                                                 "kind:review" if spec.tools_profile == "review" else "kind:task"]) if t][:8]
    body["observability_metadata"] = {k: v for k, v in {
        "projects": ",".join(spec.projects), "tools_profile": str(spec.tools_profile or ""),
        "worktree": "native" if spec.native_tree else "canonical"}.items() if v}
    if spec.iterations:
        body["max_iterations"] = int(spec.iterations)
    return body


def _create_status(error):
    """The HTTP status a failed create carries (urllib's `code`, requests' `response.status_code`), or None."""
    return getattr(error, "code", None) or getattr(getattr(error, "response", None), "status_code", None)


def _create_retryable(error):
    """A 5xx (the canvas cuts the worktree under a 30 s timeout of its own, and a slow filesystem passes it), or a connection that
    dropped. A 4xx is the canvas refusing deliberately and will refuse identically next time."""
    status = _create_status(error)
    if status is not None:
        return int(status) >= 500
    # The canvas layer turns a dropped connection and a 5xx into CanvasUnavailable (a RuntimeError, not an OSError).
    return isinstance(error, (OSError, _canvas.CanvasUnavailable))  # requests' ConnectionError and Timeout are OSErrors too


def room_lineage_fields(serves, task, owner_started, reader=None):
    """What a new room's record says before the canvas creates it (`start_conversation`): the room it serves (`task_of`), its task, a person's own start
    (`owner_started`) and what a reviewer room asks the gateway for (`review_reader`, read by `room_reader_of`). Only the fields that are set."""
    return {k: v for k, v in (("task_of", serves), ("task", task), ("owner_started", bool(owner_started)),
                              ("review_reader", reader if isinstance(reader, dict) else None)) if v}


def room_reader_of(cid):
    """The reader a reviewer room asks the gateway for (`review_reader` on its record, written before the room is created: `review.start.start_reviewer`),
    or None. Read wherever the room's spend header is written - its creation, the panel's key, a lane switch - so no switch drops it."""
    try:
        found = (_records.peek_goal(cid) or {}).get("review_reader") if cid else None
    except Exception:                                             # noqa: BLE001 - no record read: no reader asked, the room runs as before
        return None
    return found if isinstance(found, dict) else None


def switch_llm(cid, llm, post=None):
    """THE one `switch_llm` request of a room (`flow-builders-ratchet`: one route, one body shape `{"llm": ...}`); every switch builds its
    LLM object and posts it here."""
    return (post or _canvas.oh_post)("/conversations/%s/switch_llm" % cid, {"llm": llm})


def provision_room(cid, lane="", task="", project="", keys=None, key_required=False, get=None, post=None, verify_landed=False):
    """Put a created, idle room on its lane, under its own gateway key, with the rig's spend header - before its first model call.

    One switch carries all three: the room's own resolved LLM with only the model (the lane, when given), the key and the headers
    changed, so the profile's retries and timeouts survive. The key is minted by `keys` (`room_keys`: `mint`, `remember`, `revoke`) when
    the caller holds the management token; else the room's own kept key (`room_key_for`), else the shared one - unattributed by key, but
    named by the header. `key_required` makes a failed mint a refusal (`RoomRefused`), as the panel always has: a keyless room is an
    unaccountable one. `verify_landed` reads the room back and refuses a switch that answered 200 and did nothing (first-write-wins on
    `usage_id`). Returns {"lane", "keyed", "key_why"}."""
    get = get or _canvas.oh_get
    post = post or _canvas.oh_post
    lane = _ladder.base_lane(lane) if lane else ""
    if lane == _ladder.LAST_CHANCE_LANE:
        switch_profile(cid, lane)
        return {"lane": lane, "keyed": "", "key_why": _ladder.RUNG_KEY_WHY}
    info = get("/conversations/" + str(cid)) or {}
    llm = {k: v for k, v in (((info.get("agent") or {}).get("llm")) or {}).items() if v is not None and k != "is_subscription"}
    if not llm.get("model"):
        raise RuntimeError("the room reports no model")
    if lane:
        llm["model"] = _ladder.lane_model(llm["model"], lane)
    if _config.LITELLM_URL:
        llm["base_url"] = _config.LITELLM_URL
    value, alias, key_why = "", "", ""
    if keys is not None:
        try:
            value, alias = keys.mint(cid, task, project)
        except Exception as e:                                    # noqa: BLE001
            value, alias, key_why = "", "", str(e)[:200]
        if not value:
            key_why = key_why or "the gateway returned no key"
            if key_required:
                raise RoomRefused(cid, "no key could be minted for this room, so it was not started: %s" % key_why, "key")
    api_key = value or room_key_for(cid) or _config.LITELLM_KEY
    if not api_key:
        # `api_key` reads back as null: a switch without one would leave the room with no key at all. The profile already carries
        # the shared key, so the room runs on it, unattributed, rather than not at all.
        raise RuntimeError("no gateway key to switch with - the room stays on its profile's own LLM")
    llm["api_key"] = api_key
    # A fresh registry id for this switch: the SDK keeps the first LLM per `usage_id`, so a copy of the room's own LLM (its old id)
    # was dropped silently - a re-keyed room kept its revoked key (cef83df6, 2026-10-10). The id names the key, so a switch onto the
    # same key reuses what that id holds, and a new key is always a first write.
    llm["usage_id"] = switch_usage_id(_ladder.base_lane(llm["model"].split("/")[-1]), rung=(alias or "kept")[-24:])
    llm.update(sdk_llm_patience(_ladder.base_lane(str(llm.get("model") or ""))))
    # A witness, and a second belt: `api_key` is write-only and reads back as null, so a field that does read back is the only proof
    # the swap landed - and the header names the room if the key path ever fails (the proxy reads it into `spend_logs_metadata`).
    llm["extra_headers"] = dict(llm.get("extra_headers") or {}, **_gateway.spend_metadata(CALLER_ROOM, room=cid, task=task, project=project,
                                                                                         reader=room_reader_of(cid)))
    try:
        switch_llm(cid, llm, post)
        if verify_landed:
            landed = (((get("/conversations/" + str(cid)) or {}).get("agent") or {}).get("llm")) or {}
            if landed.get("usage_id") != llm["usage_id"] or not (landed.get("extra_headers") or {}).get(_spendmeta.SPEND_HEADER):
                raise RuntimeError("switch_llm answered 200 and the room still carries the old LLM - first-write-wins on usage_id %r"
                                   % llm.get("usage_id"))
    except Exception:                                             # noqa: BLE001
        if value and keys is not None:
            try:
                keys.revoke(cid)                                  # a key nothing uses is a key nobody revokes
            except Exception:                                     # noqa: BLE001
                pass
        raise
    if value:
        # The same value in the sandbox's environment, for anything the room runs that talks to the gateway itself; and in the canvas's
        # profile store, where a later lane switch reads it back encrypted without ever seeing it (`room_key_for`). Neither is fatal.
        try:
            post("/conversations/%s/secrets" % cid, {"secrets": {"LITELLM_API_KEY": {"kind": "StaticSecret", "value": value}}})
        except Exception as e:                                    # noqa: BLE001
            _common.log("room secret:", "%s: %s" % (str(cid)[:8], str(e)[:160]))
        try:
            keys.remember(cid, value, llm.get("model"), llm.get("base_url"))
        except Exception as e:                                    # noqa: BLE001
            key_why = "the key was minted but not kept, so a later lane switch loses it: %s" % str(e)[:160]
    return {"lane": lane, "keyed": alias if value else "", "key_why": "" if value else (key_why or "no key of its own: the shared key, named by the header")}


ROOM_KEY_WAIT = 20      # seconds the caller waits for the panel; the panel's own mint is bounded below this (review-server ROOM_KEY_DEADLINE)


MINT_TIMED_OUT = _PerThread(False)    # whether THIS thread's last `request_room_key` ended in a timeout (a transient) and not in an answer or a refusal


def request_room_key(cid, lane="", task="", project=""):
    """Ask the panel to put an existing idle room on its own gateway key (and lane): the panel holds the management token, this
    container does not. The panel runs `provision_room` itself, so the plaintext key never passes through here. None when there is no
    panel to ask, no token to ask with, or it refused or did not answer within `ROOM_KEY_WAIT` - the caller then runs the shared-key path
    (a short wait: a room is idle until this returns, and the panel gives up on a late mint rather than switching a room that has started)."""
    MINT_TIMED_OUT[0] = False
    url = _config.PANEL_BASE_URL
    try:
        token = open(_config.PANEL_TOKEN_FILE, encoding="utf-8").read().strip() if url else ""
    except OSError:
        token = ""
    if not (url and token):
        return None
    try:
        r = requests.post(url.rstrip("/") + "/api/dash/room-key", timeout=ROOM_KEY_WAIT, headers={"X-Panel-Token": token},
                          json={"cid": str(cid), "lane": lane, "task": task, "project": project})
        answer = r.json() if r.status_code < 300 else {}
    except Exception as e:                                        # noqa: BLE001
        MINT_TIMED_OUT[0] = isinstance(e, requests.exceptions.Timeout)
        _common.log("room key:", "%s: the panel did not answer: %s" % (str(cid)[:8], str(e)[:120]))
        return None
    if not (isinstance(answer, dict) and answer.get("ok")):
        _common.log("room key:", "%s: the panel refused: %s" % (str(cid)[:8], str((answer or {}).get("error") or r.status_code)[:140]))
        return None
    return answer


def create_room(spec, post=None, get=None, keys=None, settings=None, on_retry=None, verify=None, verify_landed=False, attempts=None):
    import rigcore.common.agentwork as agentwork
    with agentwork.project_execution(spec.projects):
        return _create_room(spec, post=post, get=get, keys=keys, settings=settings, on_retry=on_retry,
                            verify=verify, verify_landed=verify_landed, attempts=attempts)


def _create_room(spec, post=None, get=None, keys=None, settings=None, on_retry=None, verify=None, verify_landed=False, attempts=None):
    """Create one room from its spec: the hook guard, the create (retried on a 5xx), the title, then - for a room built from an agent
    profile, which is created idle - its lane, key and spend header. Returns the canvas's answer with `rig_lane`, `keyed` and `key_why`.

    The caller keeps what is its own: the bridge its claims, topics and goal; the panel its admission, its worktree sweep (`on_retry`, run
    before each attempt), its guard read-back (`verify(cid)`: "" or why not -> `RoomRefused`), its branch and its brief. `post`/`get`
    are the canvas calls (default: this process's own client); `keys` is a `room_keys`-like object when the caller can mint."""
    held_why = _quiesce.quiesce_hold_refusal()     # the one creation every room passes (force and the panel's dispatch skip the gate): the window's hold
    if held_why:
        raise RoomNotBuilt(held_why)
    post = post or _canvas.oh_post
    hooks = spec.hook_config or canvas_hooks()
    if not hooks:
        # The guard goes with the room, or the room does not go: without `hook_config` a room has no pre_tool_use guard at all, and the
        # canvas takes hooks only here, at creation (room decbf9ea wrote a review round's edits into a project's main tree that way).
        raise RuntimeError("no pre_tool_use guard (%s is unreadable or empty) - not starting a conversation without it: "
                           "a room without it can write into the project's main tree" % _config.HOOKS_PATH)
    profile_id = spec.profile_id or (agent_profile_id(spec.agent_profile) if spec.agent_profile else "")
    if spec.agent_profile and not profile_id:
        if spec.agent_profile in ROLE_PROFILES:
            profile_id = ""                                       # a reviewer or resolver never degrades to a profile with more tools
        else:
            profile_id, spec.agent_profile, _why = resolve_agent_profile(spec.agent_profile)
    if not profile_id and not (spec.settings_ok and not spec.agent_profile):
        # The one gate for every creation path: a room built from the settings carries the admin `serverkit` set, and a worker room on
        # the canvas default has no test runner at all (rooms ba8ed6fb and 391e548c, 2026-10-13). No profile, no room.
        _common.log("profile:", "no room for role %s: its agent profile %r cannot be determined" % (spec.role, spec.agent_profile))
        raise RoomNotBuilt("the agent profile of a %s room cannot be determined" % spec.role)
    if not profile_id and spec.key_required and not spec.native_tree:
        # a room built from the settings with no native tree starts on its create, before a key could be put on it: one that must have a key is not made
        raise RoomNotBuilt("a %s room that must have a gateway key of its own cannot start from the settings before its key is put on it" % spec.role)
    if not profile_id and settings is None:
        settings = canvas_agent_settings(spec.tools_profile, spec.projects, room=spec.room_cid, task=spec.task, project=spec.project)
    body = create_body(spec, profile_id, hooks, settings)
    _canvas.body_unknown_keys(body)
    attempts = max(1, int(attempts or _config.CREATE_ATTEMPTS))
    created = {}
    for attempt in range(1, attempts + 1):
        if attempt > 1 and spec.native_tree:
            # A failed native-tree create may have left a half-made worktree under the id it used (the canvas names the tree after the
            # id, and cuts it under its own 30 s timeout); `on_retry` sweeps what it can, but a retry on the same id would meet the
            # leftover. Every attempt gets an id of its own; the answer's `id` is the one that exists.
            import uuid
            spec.room_cid = body["conversation_id"] = str(uuid.uuid4())
        if on_retry:
            on_retry(attempt)
        try:
            created = post("/conversations", body) or {}
            break
        except Exception as e:                                    # noqa: BLE001
            if attempt >= attempts or not _create_retryable(e):
                raise
            _common.log("room:", "creation failed (attempt %d of %d): %s" % (attempt, attempts, str(e)[:90]))
            time.sleep(_config.CREATE_BACKOFF)
    cid = created.get("id")
    if cid and spec.title:
        try:
            _canvas.oh_patch("/conversations/" + str(cid), {"title": str(spec.title)[:200]})
        except Exception as e:                                    # noqa: BLE001
            _common.log("conversation:", "could not set the title: %s" % str(e)[:80])
    if cid and verify:
        problem = verify(cid)
        if problem:
            raise RoomRefused(cid, problem, "guard")
    created["rig_lane"], created["keyed"], created["key_why"] = "", "", ""
    created["rig_profile_id"] = profile_id
    on_rung = key_from_rung(spec.lane)                              # the last-chance lane spends on the ladder's own key, by room
    # A room built from the settings is idle too when it has a native tree (its assignment goes last): one that must have a key gets it the same way.
    if cid and (profile_id or (spec.key_required and spec.native_tree)):
        # Before anything can start the room (the goal, the brief): its lane, its key and its spend header, in one switch.
        try:
            done = None
            if keys is None and spec.key and not (spec.key_required and on_rung):
                done = request_room_key(cid, spec.lane, spec.task, spec.project)
                if isinstance(done, dict) and done.get("keyed"):
                    note_mint_answered()                          # the panel mints again: a refusal kept from before is over
            if not done and keys is None and spec.key_required and not on_rung:
                raise RoomRefused(cid, "no key could be minted for this room, so it was not started: the panel did not mint one", "key",
                                  transient=bool(MINT_TIMED_OUT[0]))
            if not done:
                done = provision_room(cid, spec.lane, spec.task, spec.project, keys=keys if spec.key else None,
                                      key_required=spec.key_required, get=get, post=post, verify_landed=verify_landed)
            created["rig_lane"], created["keyed"], created["key_why"] = done.get("lane", ""), done.get("keyed", ""), done.get("key_why", "")
        except RoomRefused:
            raise
        except Exception as e:                                    # noqa: BLE001
            created["key_why"] = str(e)[:200]
            _common.log("profile:", "%s: the LLM did not switch: %s" % (str(cid)[:8], str(e)[:120]))
        if keys is None and spec.key_required and not created["keyed"] and not on_rung:
            # this process cannot mint (no management token) and the panel did not: the room is idle, made no call, and does not start keyless
            raise RoomRefused(cid, "no key could be minted for this room, so it was not started: %s"
                              % (created["key_why"] or "the panel did not mint one")[:200], "key")
    return created


def _tip_in(where, ref="HEAD"):
    """The full commit `ref` names in the repository at `where` (read through the canvas shell), "" when it cannot be read."""
    if not where:
        return ""
    try:
        out = _canvas.oh_post("/bash/execute_bash_command", {"command": "git -C %s rev-parse %s" % (shlex.quote(where), shlex.quote(ref)), "timeout": 60}) or {}
    except Exception:                                             # noqa: BLE001
        return ""
    tip = str(out.get("stdout") or "").strip()
    return tip if re.fullmatch(r"[0-9a-f]{40}", tip) else ""


def unnamed_task_room(cid):
    """True when `cid` is a room the rig made for a task (its branch is `task/...`) and no task name can be read for it - neither its record nor its
    canvas tag. A room that continues it cannot be asked the park, the caps or the ledger: it waits until the name can be read."""
    return str((_records.recall_goal(cid) or {}).get("branch") or "").startswith("task/") and not task_of_room(cid)


def record_new_room(cid, projects, task, inherit_from="", tree=""):
    """A worker room was opened for `task`: the ONE place that stamps what retry-by-cause needs (docs/research/2026-10-15), whoever opened it - an heir, a
    findings room, a clean round, a fix-round child. `start_head` goes on its goal record (an heir starts at the tip of the branch it is handed, a fresh
    room at the head of its own tree), and the room is counted once: the day's ledger (`roomburn`) and this version of the task file (`editsig`).
    Bookkeeping: it never stops a room from starting."""
    project = projects[0] if projects else ""
    try:
        tip = ""
        if inherit_from:
            branch = str((_records.recall_goal(inherit_from) or {}).get("branch") or "")
            tip = _tip_in("%s/%s" % (_config.CANVAS_PROJECT_ROOT, project), branch) if branch else ""
        tip = tip or _tip_in(tree)
        if tip:
            _records.update_goal(cid, lambda row: row.update({"start_head": tip}) or row, light=True)
        _editsig.observe(_config.SNAP_DIR, project, task, _editsig.file_sig(_config.CANVAS_PROJECT_ROOT, project, task))       # the version entry first (as the panel dispatch does)
        _roomburn.note(_config.SNAP_DIR, "opened", cid, inherit_from or "", project, task)
        _editsig.note_room(_config.SNAP_DIR, project, task)
    except Exception as e:                                        # noqa: BLE001
        _common.log("room:", "%s: not recorded as opened: %s" % (str(cid)[:8], str(e)[:100]))


class _Start:
    """What `start_conversation` hands from phase to phase (`_start_guards`, `_create_canvas_room`, `_send_first_brief`): the call's own arguments,
    then what each phase leaves for the next. Like `_Poll` in `rigcore.loop`: a phase reads what it needs at its top and writes back what the next
    one reads. A phase that can refuse returns None for the refusal the function gave and the carrier itself when the start goes on."""

    def __init__(self, text, title, projects, tools_profile, tier, force, needs_claim, parent, work_dir, extra_tools, no_topic, inherit_from, max_iterations, keep_native_branch, agent_profile, before_brief, reviewer, owner, of, topic_by_caller, role, task, reader):
        self.text = text
        self.title = title
        self.projects = projects
        self.tools_profile = tools_profile
        self.tier = tier
        self.force = force
        self.needs_claim = needs_claim
        self.parent = parent
        self.work_dir = work_dir
        self.extra_tools = extra_tools
        self.no_topic = no_topic
        self.inherit_from = inherit_from
        self.max_iterations = max_iterations
        self.keep_native_branch = keep_native_branch
        self.agent_profile = agent_profile
        self.before_brief = before_brief
        self.reviewer = reviewer
        self.owner = owner
        self.of = of
        self.topic_by_caller = topic_by_caller
        self.role = role
        self.task = task
        self.reader = reader
        self.room_cid = self.native_tree = self.continuing = self.named_task = self.room_task = None
        self.created = self.outbox_hint = self.profile_id = self.room_tree = None


def _start_guards(d):
    """The guards before any room is made: the room's uuid, the project claim, the task already done, the task's hold, the quiesce window and the
    places (`admission.may_start`). None when one of them refused (queued or logged, as the function did), else `d` with `room_cid`, `native_tree`,
    `continuing`, `named_task` and `room_task` on it."""
    force, inherit_from, needs_claim, of, owner, parent, projects = d.force, d.inherit_from, d.needs_claim, d.of, d.owner, d.parent, d.projects
    reviewer, task, text, tier, title, topic_by_caller, work_dir = d.reviewer, d.task, d.text, d.tier, d.title, d.topic_by_caller, d.work_dir
    import uuid
    room_cid = str(uuid.uuid4())
    KEY_REFUSED[0] = ""
    # rig-canvas-25: the homegrown tree (worktree_make, gated by WORKTREE_TASKS) is gone - the
    # native one below has been the only reachable path in production since WORKTREE_TASKS became
    # "1" in compose.yaml, well before this patch (that already made this guard identical to the
    # old fallback's own guard, so `not native_tree` there was always false). The directory is
    # given from above — we do not make a tree. That is how a reviewer arrives: it reads somebody
    # else's tree, and its own would mean its own branch off master — reading the wrong code,
    # plus a needless 50 MB and a test database. The native tree is made by the server
    # (`worktree: true` in the body).
    native_tree = bool(_config.NATIVE_WORKTREE and projects and not parent and not work_dir)
    # A room that continues another (an heir, a fix round, a reviewer, a resolver) is never queued: a queue entry starts a NEW room on a
    # fresh branch from base, with no link to the room it was meant to continue.
    continuing = bool(inherit_from or parent or of or reviewer)
    # A room with a tree of its own needs no claim on the project: the claim is for rooms that share the main tree.
    if projects and needs_claim and not native_tree:
        busy_projects = projects_taken(projects)
        if busy_projects:
            if not continuing:
                queue_task(text, title, projects, tier,
                           "busy: %s" % ", ".join("%s by %s" % pair for pair in busy_projects), task=str(task or ""))
            _common.log("claim:", "%s, %s" % ("room refused" if continuing else "task deferred", busy_projects))
            return None
    # A task that is already done on the project's base branch gets no room - not a new one, a heir, a fix round or a clean round,
    # and not with `force` either (`common.taskdone`; the sweep `rigcore.superseded` closes the rooms it already has). A reviewer or
    # resolver serves a merge and is exempt (`admission.task_done_refusal`).
    # An heir's task is the predecessor's by record AND by canvas tag (`task_of_room`): the record alone left a room stamped with a task (`room_task`
    # below) that no gate and no ledger row ever saw - 2026-10-18, daf6e88a opened on a parked task with neither a refusal nor a count.
    named_task = str(task or "") or (task_of_room(inherit_from) if inherit_from else "")
    if inherit_from and not named_task and not reviewer and unnamed_task_room(inherit_from):
        _common.log("gate:", "the room does not start: %s continues a task room whose task cannot be named now - no hold or cap can be asked" % str(inherit_from)[:8])
        return None
    # The task every room made here carries (record and tag): its own, else that of the room it serves. A reviewer or resolver is no task
    # of its own, and without the name each takes a project place of its own (`places.places_of` groups the rooms of one task).
    served_room = of or parent or inherit_from
    room_task = named_task or (task_of_room(served_room) if served_room else "")
    done_why = _admission.task_done_refusal(projects, named_task, replaces=str(inherit_from or ""), reviewer=reviewer)
    if done_why:
        _common.log("gate:", "the room does not start: %s" % done_why)
        return None
    # The owner's turn (`parked`), the task file's own `blocked_on:` / `done/`, an operator stop: no heir, clean round, findings room or
    # fix round opens on such a task - not with `force` either; a person's explicit act (`owner`, or a /new they typed) may override.
    hold_why = _admission.task_hold_refusal(projects, named_task, replaces=str(inherit_from or ""), reviewer=reviewer,
                                            operator=bool(owner or topic_by_caller))
    if hold_why:
        _common.log("gate:", "the room does not start: %s" % hold_why)
        return None
    held_why = _quiesce.quiesce_hold_refusal()     # the window's rig-wide hold: not even with `force`; a clean refusal here, `create_room` is the backstop
    if held_why:
        _common.log("gate:", "the room does not start: %s" % held_why)
        return None
    if not force:
        # The one gate (`rigcore.admission`, rule `common.places.admit`): the rig's lanes and the project's places. A heir
        # (`inherit_from`) replaces its predecessor, so the predecessor is not counted against it; a reviewer or helper
        # room is a lane unless `rooms.count_reviewers` is off. Neither is a task, so a refusal is never queued as one.
        ok, why = _admission.may_start(
            projects, _roomtask.of_room(inherit_from) if inherit_from else "",
            replaces=str(inherit_from or ""), reviewer=reviewer, owner=owner, cid=room_cid, lane=str(tier or ""),
            budget_task=room_task, serves=str(served_room or ""))                    # the places see no task for a reviewer or resolver; the run's money does: the task it serves
        if not ok:
            NO_PLACE[0] = str(why or "no place")
            if not continuing:
                queue_task(text, title, projects, tier, why, task=str(task or ""))
            _common.log("gate:", "%s: %s" % ("the room does not start" if continuing else "task deferred", why))
            return None
    d.room_cid, d.native_tree, d.continuing, d.named_task, d.room_task = room_cid, native_tree, continuing, named_task, room_task
    return d


def _create_canvas_room(d):
    """The canvas room's creation: the heir's tree key in its text, the directory checks, the room spec, the run-budget key gate, the lineage record,
    the one create, the native tree put in order, the project claim, the goal, the room's fields, the outbox hint, the topic, the branch, the
    secrets, the tier and `before_brief`. None when the start was refused (queued or logged, as the function did), else `d` with `created`,
    `outbox_hint`, `profile_id`, `room_tree` and `text` on it."""
    agent_profile, before_brief, continuing, extra_tools, inherit_from, keep_native_branch = (
        d.agent_profile, d.before_brief, d.continuing, d.extra_tools, d.inherit_from, d.keep_native_branch)
    max_iterations, named_task, native_tree, needs_claim, no_topic, of, owner = (
        d.max_iterations, d.named_task, d.native_tree, d.needs_claim, d.no_topic, d.of, d.owner)
    parent, projects, reader, reviewer, role, room_cid, room_task, task = (
        d.parent, d.projects, d.reader, d.reviewer, d.role, d.room_cid, d.room_task, d.task)
    text, tier, title, tools_profile, topic_by_caller, work_dir = d.text, d.tier, d.title, d.tools_profile, d.topic_by_caller, d.work_dir
    # A heir's DONE WHEN names its own tree key, which is only known now (`common.prompts.WORKTREE_SLOT`).
    text = str(text or "").replace(_prompts.WORKTREE_SLOT, room_cid[:8])
    # A conversation started in a released tree's path gets the directory made and `git init` run in
    # it by the agent server, and everything after reads an empty repository on master. Refuse first.
    given_dir = _records.parent_working_dir(parent) or work_dir
    # A resolver is `reviewer` for admission only (no task, no place): it edits files, so it is given no directory - the server makes it a
    # tree of its own, cut from the base (`native_tree`), where `merge.conflicts.prepare_conflict_tree` squash-merges the branch before its brief.
    # A directory handed from above is what the guard is about; this one has none to hand, and the guard refused it ("no directory", 2e79ccc0).
    if reviewer and not (native_tree and role == "resolver") and not _git._tree_of(given_dir or ""):
        # A reviewer in a project's main tree can switch what every merge starts from with one `git checkout`.
        raise RuntimeError("a reviewer without a tree of its own (%s): not starting in the project's main tree" % (given_dir or "no directory"))
    if given_dir and _git.tree_missing(given_dir):
        raise RuntimeError("working directory %s is a released tree (no .git): not starting a conversation in it, "
                           "the canvas would run an empty git init there" % given_dir)
    spec = room_spec(role or ("heir" if inherit_from else "chat"), text, projects, title=title, task=task, parent=parent,
                     inherit_from=inherit_from, of=of, work_dir=given_dir, agent_profile=agent_profile,
                     tools_profile=tools_profile, lane=tier, max_iterations=max_iterations, extra_tools=extra_tools,
                     no_topic=no_topic, native_tree=native_tree, room_cid=room_cid)
    # rig-bridge-42: the room's own working directory, filled in below once the canvas reports it
    # and read by the brief in the last statement of this function.
    room_tree = ""
    outbox_hint = ""
    serves = str(of or inherit_from or "")
    # With a run budget configured, a TASK room of the rig's own (an heir, a fix round, a reviewer or resolver serving a task, a queued start) gets a key
    # of its own or does not start: a keyless room's spend cannot be told, and every later paid move of its run would be held for it. A person's own
    # start and a room of no task are no run's money (owner rule); with no budget nothing changes (I10).
    spec.key_required = key_required_for(room_task, bool(owner or topic_by_caller))
    # The panel refused a key a moment ago (`mint_refused_recently`, kept for every process of the host): such a room is refused here, before its
    # canvas create and before its record - not created, waited for up to `ROOM_KEY_WAIT` and deleted again on every pass of every caller.
    mint_held = mint_refused_recently() if spec.key_required and not key_from_rung(spec.lane) else ""
    if mint_held:
        why = "no key could be minted for this room a moment ago (%s); not asked again for %d s" % (mint_held[:160], _waits.KEY_MINT_RETRY_S)
        NO_PLACE[0] = KEY_REFUSED[0] = why
        if not continuing:
            queue_task(text, title, projects, tier, why, task=str(task or ""))
        _common.log("gate:", "%s: %s" % ("the room does not start" if continuing else "task deferred", why))
        return None
    # The in-flight reservation, BEFORE the canvas is asked to make anything: between a start's decision and the
    # canvas's answer the room is invisible to both census legs (`rigcore.panel.basecensus`), and a base pin could
    # move into exactly that gap - under a room that was already being built. The mark goes on the room's record
    # under EVERY involved project's policy lock at once, in sorted project order, and those locks are HELD
    # through the record write itself - not released between the policy read and the durable mark, so a pin's
    # move (the same project's policy lock) cannot land in between - with the record's own lock taken INSIDE
    # them, never before. With the policy gate on, a project whose pin cannot be read refuses the start here
    # rather than building a room over a policy nobody read; a mark the record would not take refuses it too
    # (an invisible room is the exact gap the mark closes); a host that never opted in reads no store and gains
    # no refusal. A room of no project reserves nothing (nothing can land in one), which is why a person's chat
    # is made no record of its own here either.
    lineage_cid = spec.room_cid
    try:
        reserved = _records.base_pin_reserve_start(projects, lineage_cid, policy_held=_policylock.policy_held)
    except ValueError as error:
        why = ("the project name of this room cannot key a base pin record (%s) - it does not start on a policy "
               "nobody can read" % str(error)[:120])
        NO_PLACE[0] = str(why)
        if not continuing:
            queue_task(text, title, projects, tier, why, task=str(task or ""))
        _common.log("gate:", "%s: %s" % ("the room does not start" if continuing else "task deferred", why))
        return None
    except _policylock.PolicyBusy as error:
        why = ("the base pin policy of this room is locked by %s - the start is held, not made on a policy "
               "nobody can read" % str(error.holder or "")[:40])
        NO_PLACE[0] = str(why)
        if not continuing:
            queue_task(text, title, projects, tier, why, task=str(task or ""))
        _common.log("gate:", "%s: %s" % ("the room does not start" if continuing else "task deferred", why))
        return None
    if reserved is None:
        # None answers the two questions no store could - an unreadable pin, or a mark the record would not
        # take. Either way the start is held: it is the gap the mark exists to close.
        why = ("the base pin of this room could not be reserved (the store is missing, corrupt or unreadable, "
               "or the record would not take the mark) - it does not start on a guessed base")
        NO_PLACE[0] = str(why)
        if not continuing:
            queue_task(text, title, projects, tier, why, task=str(task or ""))
        _common.log("gate:", "%s: %s" % ("the room does not start" if continuing else "task deferred", why))
        return None
    if serves or room_task or owner or topic_by_caller:
        # BEFORE the create, with the lineage: the first notice and the start gate read the room's task from this record. `owner_started`: a person's
        # own start (`owner`, a /new they typed) - the only room `review.parkhold` leaves running on a parked task.
        try:
            _records.update_goal(lineage_cid, lambda row: row.update(room_lineage_fields(serves, room_task, bool(owner or topic_by_caller), reader),
                                                                     **{_ladder.KEY_STAMP: _ladder.KEY_STAMP_VERSION}),
                                 light=True)
        except Exception as e:                                # noqa: BLE001
            _common.log("topic:", "the lineage was not recorded: %s" % str(e)[:100])
    # The one create: the guard, the body (the standing instruction beside the profile), the title, then the lane, the key and the
    # spend header of a profile-built room - all `create_room`'s, the same for the panel's rooms.
    try:
        created = create_room(spec)
    except RoomRefused as refused:
        if refused.kind != "key":
            raise
        _records.move_unstarted_goal(lineage_cid, refused.cid)      # a retried native-tree create made the room under an id of its own
        if not refused.transient:                             # a mint that only timed out is not a refusal: the next start asks again
            note_mint_refused(refused.why)
        drop_unstarted_room(refused.cid, refused.why)
        NO_PLACE[0] = KEY_REFUSED[0] = str(refused.why)
        if not continuing:
            queue_task(text, title, projects, tier, refused.why, task=str(task or ""))
        _common.log("gate:", "%s: %s" % ("the room does not start" if continuing else "task deferred", refused.why))
        return None
    except RoomNotBuilt:
        try:
            _records.discard_unstarted_goal(lineage_cid)          # nothing exists on the canvas: the record written for it is no room of any run
        except Exception:                                     # noqa: BLE001
            pass
        raise
    if created.get("id") and str(created["id"]) != str(lineage_cid):
        _records.move_unstarted_goal(lineage_cid, created["id"])    # the lineage under the id the room really has (a retried native-tree create)
    profile_id = created.get("rig_profile_id") or ""
    tier = spec.lane
    if created.get("id"):
        # A net under destructive commands: the watchdogs cover git and the database, this one covers the shell.
        arm_conversation(created["id"])
        # And we photograph the tree: otherwise at the end there is no telling this run's changes from the earlier ones.
        _git.snapshot_tree(created["id"], projects)
        # The native tree: we put it on our default branch and give the branch a readable name while the agent
        # is still doing nothing. A claim on the project is not needed — the task's tree is its own.
        if native_tree:
            needs_claim = False
            try:
                info = _canvas.oh_get("/conversations/" + created["id"]) or {}
                tree = str(((info.get("workspace") or {}).get("working_dir")) or "")
                # rig-bridge-42: kept for the brief at the end of this function. `tree` is local to
                # this try, and the rebase below can fail without the directory being unknown - the
                # canvas has already answered by this line.
                room_tree = tree
                native_branch = "openhands/%s" % created["id"]
                nice = native_branch if keep_native_branch else _git.branch_name(created["id"], title or text[:40], projects)
                rebased, observed_native = (False, "")
                if tree:
                    rebased, observed_native = _git.worktree_rebase_to_local(
                        tree, projects[0], nice, native_branch)
                if rebased:
                    fresh = _records.recall_goal(created["id"]) or {}
                    fresh["worktree"] = tree.rsplit("/", 1)[0]
                    if not keep_native_branch:
                        fresh["branch"] = nice
                    fresh["native_branch"] = observed_native or native_branch
                    _records.save_goal(created["id"], fresh)
                    # We bring the test container up in advance: otherwise the task's first run pays for
                    # bringing it up in the middle of the work.
                    try:
                        _git.warm_tree(created["id"], projects[0])
                    except Exception:                     # noqa: BLE001
                        pass
                    # We do NOT commission a memory of the project here. Measured 2026-08-29: conversation
                    # 97fe6423 got its task, then "First — a memory of the project", and finished with an
                    # empty branch and a last word about PROJECT-BRIEF.md. A second commission from the same
                    # owner, and with the word "first" in it, reads as work: this had already broken reviewers,
                    # and there the rule was moved out of the brief. One conversation — one piece of work.
                    # Memories are written by separate runs, which is how three projects got theirs;
                    # `prep_brief` stays for them.
                    # rig-canvas-25: the manual tag-patch that used to sit here is gone -
                    # `save_goal` just above already mirrors `branch`/`native_branch`/
                    # `worktree`/`worktreekey`/`projects` into the conversation's own tags via
                    # `tags_mirror` (TAG_FIELDS). This call, always running after it, wrote
                    # tags as a full replacement rather than a merge and was silently erasing
                    # the `nativebranch` tag `tags_mirror` had just set.
            except Exception as e:                               # noqa: BLE001
                _common.log("tree:", "the native tree was not put in order: %s" % str(e)[:120])
        # A project is taken by one task at a time, and it works in a branch of its own: a branch changes files
        # under every agent at once, so without a claim this is impossible.
        branch = None
        if projects and needs_claim:
            taken, busy = _git.claim_projects(created["id"], projects)
            if taken:
                branch, _started = _git.git_start_branch(created["id"], projects, title or text[:40])
            else:
                # A race between the check above and the claim here is possible, so we back off: a conversation
                # without a branch in somebody else's tree means two agents on the same files.
                _common.log("claim:", "not taken: %s - folding the conversation into the queue" % busy)
                # the room is deleted AND its record is given back (`drop_unstarted_room`): the in-flight
                # reservation written before the create would otherwise leave a room the census reads as one
                # that can land, for a room that never ran
                drop_unstarted_room(created["id"], "the claim was taken over: %s" % busy)
                if not continuing:
                    queue_task(text, title, projects, tier, "the claim was taken over: %s" % busy, task=str(task or ""))
                return None
        # A goal, not just a message: otherwise the conversation works one turn and stops.
        _records.set_goal(created["id"], text)
        # And we remember it together with the branch: a successor created through `/next` inherits both,
        # otherwise it opens a second line of work in the same project.
        _records.remember_goal(created["id"], text, projects)
        # The alias of the room's own gateway key (or why it has none) goes on every TASK room this creates - fix-round heirs, resolvers, queued starts
        # included - so the run budget's ledger tells a genuine mint failure (`no: ...`) from a room nobody wrote the key for. A room of no task (an
        # owner's chat) is no run's money: it carries a key it really got, never a refusal it was never meant to avoid (the dashboard shows the tag).
        # not light: the canvas tag follows the record (`TAG_FIELDS`), so the places read the task off the room itself too
        room_fields = room_keyed_fields(room_task, created)
        if room_fields:
            _records.update_goal(created["id"], lambda row: row.update(room_fields))
        if named_task and projects and not reviewer and (role or "") not in ("reviewer", "resolver"):
            record_new_room(created["id"], projects, named_task, str(inherit_from or ""), room_tree or given_dir or "")
        # rig-canvas-25: the wt_made-only "you are in your own tree" message is gone - the native
        # path's own equivalent (`worktree_brief`) is already sent with the assignment, below.
        # A room a person talks to in Telegram knows its own outbox: otherwise we are guessing the author of a
        # file again. A reviewer, a resolver or a panel task's room has no chat to deliver a file to, and the
        # hint only pulled the `ws-output` skill into it.
        # The hint never goes BEFORE the assignment: in a native tree the assignment is sent last, and a 249-character outbox
        # note as the room's first message started its run on nothing (measured 2026-10-06: an heir asked twice "please give me
        # the files"; its brief came 2h33m later). There it rides in the assignment's own message.
        if chat_room(profile_id, tools_profile, no_topic, inherit_from or parent):
            outbox_hint = _i18n.tr("outbox_hint", "/home/openhands/.openhands/outbox/%s" % str(created["id"])[:8])
        if outbox_hint and not native_tree:
            try:
                _canvas.send_message(created["id"], outbox_hint)
            except Exception as e:                            # noqa: BLE001
                _common.log("outbox:", str(e)[:100])
        # A topic per TASK, not per conversation: everything a task says - progress, a question, a review
        # verdict - lands in the one topic its key resolves to (`notify.topic_target`). A continuation (a
        # hand-over heir, a fix-round child) finds the topic of what it continues; a topic of its own is made
        # only for a new task, once. A reviewer or resolver passes `no_topic` and speaks through its task.
        try:
            home = _notify.main_chat()
            if home and str(home).startswith("-") and not no_topic and not topic_by_caller:
                spot = _notify.topic_target(
                    created["id"], name=title or text[:40],
                    make=lambda name: (home, _notify.transport().ensure_topic(home, None, name, complain=False)))
                if spot:
                    _common.log("topic:", "%s -> thread ..%s" % (str(created["id"])[:8], str(spot[1])[-3:]))
                    # the chat surface's own `bind` (the legacy shim once defined a `bind` of its own, and through
                    # it every continuation raised TypeError, was never bound and never got its lineage written).
                    _notify.transport().bind(spot[0], created["id"], thread=spot[1], named=bool(title))
                older = parent or inherit_from
                if older:
                    # The lineage in the record: the predecessor holds the topic, and we are the ones who must speak in it.
                    try:
                        fresh = _records.recall_goal(created["id"]) or {}
                        fresh["inherit_of"] = str(older)
                        _records.save_goal(created["id"], fresh)
                    except Exception:                         # noqa: BLE001
                        pass
        except Exception as e:                                # noqa: BLE001
            _common.log("topic:", str(e)[:120])
        if branch:
            try:
                row = _records.recall_goal(created["id"]) or {}
                row["branch"] = branch
                row["title"] = title or text[:60]
                _records.save_goal(created["id"], row)
            except Exception as e:                            # noqa: BLE001
                _common.log("branch:", str(e)[:120])
        push_secrets(created["id"])
        # A tier chosen for this task, rather than climbed to after five failures. Design work is a handful
        # of calls where the strongest model we have is affordable; volume work is not.
        if tier and not profile_id:
            try:
                switch_profile(created["id"], tier)
                _common.log("tools: conversation created at tier %s" % tier)
            except Exception as e:                       # noqa: BLE001 - keep the default tier
                _common.log("tier at creation:", str(e)[:140])
        if before_brief is not None:
            try:
                before_brief(created["id"], room_tree or given_dir or "")
            except Exception as e:                       # noqa: BLE001 - the brief still goes; the room checks
                _common.log("conversation:", "%s: the preparation failed: %s" % (str(created["id"])[:8], str(e)[:120]))
    d.created, d.outbox_hint, d.profile_id, d.room_tree, d.text = created, outbox_hint, profile_id, room_tree, text
    return d


def _send_first_brief(d):
    """The first message of a created canvas room: the task text for a profile-built room in a given directory, then the assignment as the last
    step for a native tree. The created conversation, or None when the canvas gave it no id."""
    created, native_tree, outbox_hint, profile_id, projects, room_tree, text = (
        d.created, d.native_tree, d.outbox_hint, d.profile_id, d.projects, d.room_tree, d.text)
    # A profile-built room in a given directory (a reviewer) was created idle: its brief goes now.
    if profile_id and not native_tree and created.get("id"):
        try:
            _canvas.send_message(created["id"], text)
        except Exception as e:                                   # noqa: BLE001
            _common.log("profile:", "%s: the task was not sent: %s" % (str(created["id"])[:8], str(e)[:120]))
    # The assignment as the last step: the tree is already on the right commit, the branch is named, the tier is chosen.
    if native_tree and created.get("id"):
        try:
            # The tree's key goes together with the assignment, in one message. Without it a run goes against
            # the canonical directory and the shared database: measured on two tasks that did exactly that.
            _canvas.send_message(created["id"], _common.NL.join([
                # rig-bridge-42: the directory the canvas reported, handed over rather than looked
                # up again - the brief used to print the tree's root, which is one level above the
                # room's own checkout and holds no repository.
                _git.worktree_brief(created["id"], projects, workdir=room_tree),
                "",
                text,
            ] + (["", outbox_hint] if outbox_hint else [])))
        except Exception as e:                                   # noqa: BLE001
            _common.log("native tree:", "the task was not sent: %s" % str(e)[:120])
    # unlike the app server, this returns the conversation itself — no polling for it to appear
    return created if created.get("id") else None



def start_conversation(text, title=None, projects=None, tools_profile=None, tier=None, force=False, needs_claim=True, parent=None, work_dir=None, extra_tools=None, no_topic=False,
                       inherit_from=None, max_iterations=None, keep_native_branch=False, agent_profile=None,
                       before_brief=None, reviewer=False, owner=False, of=None, topic_by_caller=False, role=None, task="", reader=None):
    # `reader`: what a reviewer room asks the gateway for (`review.independence.reader_ask`), written into its record with the lineage, before the
    # create, as `review_reader`: every writer of its spend header reads it there (`room_reader_of`).
    # `role` (`chat` by default, `heir` with `inherit_from`, `reviewer`, `resolver`) and `task` (the task file's slug, which an heir passes on so
    # its spend rows carry the same name as its predecessor's) go to `room_spec`: what a room is made of is decided there.
    # `topic_by_caller`: the caller makes and binds the room's topic itself (a person's /new, /next), so this
    # function must not make a second one that nothing is bound to.
    # `of`: the conversation this one serves - a reviewer's reviewed room, a resolver's conflicted room,
    # a fix-round child's parent. Written into the new room's record BEFORE the canvas creates it, so
    # that the first notice about it resolves to that room's task and its one topic (an heir passes
    # `inherit_from`, which counts as `of`). Without it a notice racing the caller's own later
    # `review_of`/`inherit_of` mark made a topic of its own (52a1a5d2, 2026-10-05).
    # `agent_profile`: a canvas agent profile name (`reviewer`, `resolver`, a predecessor's `worker-*`). The room
    # is then built from that profile, not from the global settings: no always-on worker skill for a reviewer,
    # no keyword skills, no ask tool, no outbox hint (rig-prompts-2026-10-04-bridge-made-rooms-skip-the-worker-
    # and-reviewer-profiles). A name the canvas does not offer falls back to the settings, as before.
    # `before_brief(cid, tree)`: run after the room and its tree exist and before its first message is sent.
    # `keep_native_branch`: a handover heir continues the predecessor's own task branch, so it must NOT be
    # given a `task/<slug>-<cid8>` branch of its own first - that fresh name is exactly what a failed switch
    # left behind on a11062a2 (2026-09-29). The caller switches the tree onto the task's branch itself.
    # Over the limit we do not start a new task: the agent server is single-process, and a third agent in a step
    # stops more than itself. The task is not lost — the queue takes it when a place frees up.
    # A project under another task — we do not start. The claim used to be checked after the conversation was
    # created, and a failure only written to the log: the second agent got its goal and went to work in a tree
    # standing on somebody else's branch. A condition checked and ignored is worse than one absent — it gives
    # exactly the breakage it guards against, and does it silently.
    # A tree per task. The claim existed so that two agents would not edit one tree; when each has its own, it is
    # not needed for editing — it remains only for merging, because master really is shared.
    # The room's uuid, chosen here and not by the server, and the reason is attribution rather
    # than tidiness. `canvas_agent_settings` below builds the LLM's `extra_headers`, and
    # `initial_message.run` is True, so the room's first model call happens inside the create
    # request - before `created["id"]` exists. A header written after the create would miss it.
    # `POST /api/conversations` takes the id (`conversation_id = request.conversation_id or
    # uuid4()` in `conversation_service._start_conversation`), and the worktree the server makes
    # is simply named after whatever id it ends up with - so choosing it here costs nothing and
    # makes every request of the room's life attributable, the first one included.
    d = _Start(text, title, projects, tools_profile, tier, force, needs_claim, parent, work_dir, extra_tools, no_topic, inherit_from, max_iterations, keep_native_branch, agent_profile, before_brief, reviewer, owner, of, topic_by_caller, role, task, reader)
    started = _start_guards(d)
    if started is not d:
        return started
    if _backend.is_canvas():
        started = _create_canvas_room(d)
        if started is not d:
            return started
        created = _send_first_brief(d)
        if created and created.get("id"):
            # The room really runs now: the canvas leg answers for it (a live room is a room that can land),
            # so the in-flight mark written before the create comes off its record - a room that merged would
            # otherwise read `can_land` for as long as a mark from its first moment stood.
            _records.base_pin_clear_reservation(created["id"])
        return created
    body = {"initial_message": {"content": [{"type": "text", "text": text}]}}
    if title:
        body["title"] = title
    before = {c.get("id") for c in _canvas.conversations(20)}
    _canvas.oh_post("/app-conversations", body)
    # the POST returns a start task, whose id is not the conversation id, so wait for
    # the new conversation to show up in the listing
    for _ in range(40):
        time.sleep(2)
        for c in _canvas.conversations(20):
            if c.get("id") not in before:
                return c
    return None


def profiles():
    """Named LLM profiles, from settings. Each one is a model plus its endpoint.

    Canvas has no named-profile store the bridge can drive, but it can switch a conversation's LLM
    outright — so the LiteLLM aliases themselves become the tier list, which is what /tier already
    means to the user.
    """
    if _backend.is_canvas():
        rows = _gateway.litellm_tiers()
        lst = [{"name": r["alias"], "model": _ladder.lane_model("", r["alias"] or "")}
               for r in rows if r.get("alias")]
        return lst, None
    try:
        d = _canvas.oh_get("/settings/profiles")
    except Exception as e:
        _common.log("profiles:", str(e)[:120])
        return [], None
    lst = next((v for v in d.values() if isinstance(v, list)), []) if isinstance(d, dict) else d
    active = d.get("active_profile") if isinstance(d, dict) else None
    return lst or [], active


# The name of the profile that carries one room's own gateway key. The rule is written literally here
# and in `conversation-mcp/server.py` as well as in `room_keys.profile_for`, because those three are
# separate processes with no importable module in common; it is eight characters of the room's uuid,
# which is what every other handle on a room key is keyed by.
ROOM_KEY_PROFILE = "roomkey-"
# What a Fernet token looks like (`openhands/sdk/utils/cipher.py`). Checked rather than assumed: if the
# canvas ever answered with a plaintext key here, sending it back would be a plaintext key travelling
# through this process for no reason, and falling back to the shared key is the better failure.
FERNET_PREFIX = "gAAAAA"


def room_key_for(cid):
    """This room's own gateway key, encrypted, or "" when it has none.  # a-room-speaks-with-its-own-voice

    A tier switch rebuilds the whole LLM object, so it decides which key the room spends under for the
    rest of its life. Until now that was always the shared one, and a room dispatched with a key of
    its own lost it - with its rpm limit and its budget - the first time it changed tier.

    `POST /key/{key}/regenerate`, which would have re-issued the key under the same identity, is
    Enterprise-gated on this licence and refused even to the master key (measured 2026-09-10:
    *"Regenerating Virtual Keys is an Enterprise feature"*). So the dispatcher keeps the value in the
    canvas's own LLM profile store instead, and this reads it back the way the bridge already reads the
    shared key in `canvas_agent_settings`: as a Fernet token the server decrypts itself
    (`_secrets_exposure.decrypt_incoming_llm_secrets`, called by the switch_llm route). The plaintext
    never passes through this process, and nothing here can mint, list or revoke anything.

    Every failure answers "" and is logged: a tier switch that refuses to happen is worse than a tier
    switch that loses attribution, and the caller falls back to the shared key.
    """
    stem = str(cid or "").replace("-", "")[:8]
    if len(stem) < 8:
        return ""
    name = ROOM_KEY_PROFILE + stem
    try:
        r = _canvas.request("get", "/profiles/" + name, timeout=25, headers={"X-Expose-Secrets": "encrypted"})
    except Exception as e:                                       # noqa: BLE001
        _common.log("room key:", "%s: %s" % (name, str(e)[:120]))
        return ""
    # 404 is the ordinary answer for a room the panel did not dispatch, and says nothing is wrong.
    if r.status_code == 404:
        return ""
    if r.status_code >= 300:
        _common.log("room key:", "%s -> %s %s" % (name, r.status_code, r.text[:120]))
        return ""
    try:
        got = str(((r.json() or {}).get("config") or {}).get("api_key") or "")
    except Exception as e:                                       # noqa: BLE001
        _common.log("room key:", "%s: %s" % (name, str(e)[:120]))
        return ""
    if not got.startswith(FERNET_PREFIX):
        _common.log("room key:", "%s answered something that is not an encrypted secret" % name)
        return ""
    return got


# rig-model-2026-09-30-paid-money-is-spent-only-by-an-explicit-last-rung: the lane whose money only the
# ladder's last rung may spend, and the canvas profile that keeps the one key the gateway accepts for it
# (`last_chance_gate.py` on the gateway refuses every other caller). Written here, in the same spirit as
# `ROOM_KEY_PROFILE`: the bridge cannot import the gateway's module.
RUNG_KEY_PROFILE = "rung-last-chance"


def rung_key_for(profile=RUNG_KEY_PROFILE):
    """The ladder's last-rung gateway key, encrypted, or "" when none is kept.

    Read the way `room_key_for` reads a room's key: a Fernet token out of the canvas's profile store, which
    the switch_llm route decrypts itself, so the plaintext never passes through this process. The profile
    is placed once by `last-chance-key` (host script). With no such profile the ladder cannot move a room
    onto `last-chance` at all - which is the intended failure: no key, no money spent.
    """
    try:
        r = _canvas.request("get", "/profiles/" + profile, timeout=25, headers={"X-Expose-Secrets": "encrypted"})
    except Exception as e:                                       # noqa: BLE001
        _common.log("rung key:", "%s: %s" % (profile, str(e)[:120]))
        return ""
    if r.status_code >= 300:
        _common.log("rung key:", "%s -> %s %s" % (profile, r.status_code, r.text[:120]))
        return ""
    try:
        got = str(((r.json() or {}).get("config") or {}).get("api_key") or "")
    except Exception as e:                                       # noqa: BLE001
        _common.log("rung key:", "%s: %s" % (profile, str(e)[:120]))
        return ""
    if not got.startswith(FERNET_PREFIX):
        _common.log("rung key:", "%s answered something that is not an encrypted secret" % profile)
        return ""
    return got


def switch_usage_id(name, rung=""):
    """The registry key a `switch_llm` body carries. The SDK's `LocalConversation.switch_llm` is first-write-wins
    per `usage_id`: "If an entry with that key already exists, the cached LLM is reused and the passed `llm` is
    dropped" - and the endpoint still answers 200. With one fixed id ("agent") the first switch of a room worked
    and every later one silently re-installed the first target (measured 2026-10-06 on LXC 109: rooms that had
    been switched once carry usage_id "agent", never-switched ones "default"; 96a5463c, d26bb8f8, f87a8e05 all
    logged `switch ... did not stick 1/2, 2/2` in the same second). One id per target (and rung) makes every
    switch a first write; asking for the same target again reuses what that id already holds, which is right."""
    return "agent-%s%s" % (name, ("-" + re.sub(r"[^A-Za-z0-9_.>-]+", "_", rung)) if rung else "")


def _rung_tag(timeout):
    """The registry id suffix of a switch whose timeout differs from the usual (the strong rung): the SDK keeps the FIRST LLM per
    `usage_id`, so a room that once switched to `strong` with the old timeout would silently keep it."""
    return "t%d" % timeout if timeout != int(_config.SDK_LLM_TIMEOUT) else ""


def switch_profile(cid, name, rung="", key=None):
    # Defence in depth: a fallback alias is a link in a chain, not a place for a room to live. One room
    # spent an hour retrying `reasoning-fb1` because something moved it there, so nothing may do it again.
    if re.search(r"-fb\d+$", str(name or "")):
        base = re.sub(r"-fb\d+$", "", str(name))
        _common.log("switch:", "%s is a fallback alias - using %s instead" % (name, base))
        name = base
    if name == _ladder.LAST_CHANCE_LANE and _backend.is_canvas():
        # The one lane that spends pay-as-you-go money. The room takes the ladder's own key for it, and the
        # header names the room and the rung, so the spend log can say who spent what and why. Without the
        # key this refuses (the caller reads it as a switch that did not take) and nothing is spent.
        key = rung_key_for()
        if not key:
            raise RuntimeError("no last-chance rung key (profile %s in the canvas) - the switch is cancelled"
                               % RUNG_KEY_PROFILE)
        if not _config.LITELLM_URL:
            raise RuntimeError("LITELLM_URL is not set - switching the model through the Canvas is impossible without it")
        return switch_llm(cid, {"model": _ladder.lane_model("", name),
                                "base_url": _config.LITELLM_URL,
                                "api_key": key,
                                "usage_id": switch_usage_id(name, rung or "ladder"),
                                "extra_headers": _gateway.spend_metadata("ladder-last-chance", room=cid,
                                                                         rung=rung or "ladder"),
                                **sdk_llm_patience()})
    if _backend.is_canvas() and not _config.LITELLM_URL:
        raise RuntimeError("LITELLM_URL is not set - switching the model through the Canvas is impossible without it")
    timeout = _gateway.lane_timeout(name)          # once per switch: the registry id and the body must carry the same number
    if _backend.is_canvas():
        # switch_llm wants a whole LLM object, not a profile name - so a switch rewrites the
        # api_key too, and used to rewrite it with the shared one. That took a keyed room's own
        # key, its own rpm and its own budget away in the middle of its work.
        #
        # `room_key_for` returns the room's own key in the canvas's encrypted form when the
        # dispatcher kept one, and "" otherwise. A room the bridge itself created has no key, so
        # it still switches on the shared one - unchanged behaviour, and its rows still name it
        # through `extra_headers`.
        key = room_key_for(cid) or key or _config.LITELLM_KEY
        return switch_llm(cid, {"model": _ladder.lane_model("", name),
                                "base_url": _config.LITELLM_URL,
                                "api_key": key,
                                "usage_id": switch_usage_id(name, _rung_tag(timeout)),
                                "extra_headers": _gateway.spend_metadata("bridge-tier", room=cid, reader=room_reader_of(cid)),
                                **sdk_llm_patience(name, timeout)})
    return _canvas.oh_post("/app-conversations/%s/switch_profile" % cid, {"profile_name": name})

# -- the client tool the agent asks the owner through, moved here from bridge.py


# The agent asks through this instead of writing a question as prose: the arguments come back structured,
# so nothing has to be guessed from the text. The name carries a version because a client tool's name maps to
# one schema per server process — a schema change needs a new name, not an edit.
# The name carries a version not for looks: the server keeps a registry of client tools by name, and a schema
# that has diverged from the registered one gives a 422 on the creation of any new conversation. The schema
# gained `default` and `wait_minutes` — so the name had to become v2.
ASK_TOOL = "ask_user_v2"
# Old conversations still send v1, and we have to read their questions just the same.
ASK_TOOL_NAMES = (ASK_TOOL, "ask_user_v1")
ASK_TOOL_SPEC = {
    "name": ASK_TOOL,
    "description": (
        "Ask the user a question and offer the answers as buttons in their chat. Use this instead of writing "
        "the question as plain text whenever the answer decides what you do next. Put the question in the "
        "user's language, keep each option short enough to read on a button, and set `multiple` when several "
        "options may be picked together. The answer arrives later as an ordinary user message, so finish your "
        "turn after asking rather than waiting."),
    "parameters": {
        "type": "object",
        "properties": {
            "question": {"type": "string",
                         "description": "The question, in the user's language."},
            "options": {"type": "array", "items": {"type": "string"},
                        "description": "Answers to offer; omit for an open question."},
            "multiple": {"type": "boolean",
                         "description": "True when several options may be picked together."},
            "default": {"type": "string",
                        "description": ("The option you would choose yourself if nobody answers. Set it only when being wrong is cheap to undo - a naming choice, a formatting question, which of two equivalent places to put something. Never set it for anything that deletes data, changes money, or cannot be reverted by editing a file. If you set it, the answer is applied after `wait_minutes` and the person is told it was not them who chose.")},
            "wait_minutes": {"type": "integer",
                             "description": ("How long to wait for a human answer before using `default`. Omit or 0 to wait indefinitely. A sensible value is 20-60: long enough for someone at a keyboard, short enough that a night does not cost a day.")},
        },
        "required": ["question"],
    },
}


# The guards in ~/.openhands/hooks already refuse git writes and database resets deterministically — better than
# asking. But destructive shell commands are covered by nothing, and that is exactly where the decision belongs to a person.
# The analyzer classifies them locally, without calling a model, so it costs no quota.
SECURITY_ANALYZER = {"kind": "PatternSecurityAnalyzer"}

# We ask only about high risk. A policy that asks about everything gets a reflexive "yes" and protects against nothing.
CONFIRM_POLICY = {"kind": "ConfirmRisky", "threshold": "HIGH", "confirm_unknown": False}


def arm_conversation(cid):
    """Turn on the risk analyzer and confirmations for a freshly created conversation."""
    try:
        _canvas.oh_post("/conversations/%s/security_analyzer" % cid, {"security_analyzer": SECURITY_ANALYZER})
        _canvas.oh_post("/conversations/%s/confirmation_policy" % cid, {"policy": CONFIRM_POLICY})
        return True
    except Exception as e:                                    # noqa: BLE001
        _common.log("arm:", str(e)[:140])
        return False


__all__ = ['AGENT_PROFILES_TTL', 'ALWAYS_TOOLS', 'ASK_TOOL', 'ASK_TOOL_NAMES', 'ASK_TOOL_SPEC', 'CONFIRM_POLICY', 'FERNET_PREFIX', 'RESOLVER_PROFILE', 'REVIEWER_PROFILE', 'ROLE_PROFILES', 'ROOM_KEY_PROFILE', 'RUNG_KEY_PROFILE', 'SECURITY_ANALYZER', 'TOOL_PROFILES', '_VISUAL_WORDS', '_profile_for', 'agent_profile_id', 'arm_conversation', 'canvas_agent_definitions', 'canvas_agent_settings', 'canvas_hooks', 'canvas_secrets', 'canvas_working_dir', 'chat_room', 'heir_profile', 'mcp_tools_missing', 'narrow_serverkit_url', 'pick_profile', 'profile_room_llm', 'profiles', 'projects_taken', 'push_secrets', 'queue_task', 'room_key_for', 'room_profile', 'rung_key_for', 'sdk_llm_patience', 'settings_mcp_servers', 'start_conversation', 'starting_instruction', 'switch_llm', 'switch_profile', 'switch_usage_id']
