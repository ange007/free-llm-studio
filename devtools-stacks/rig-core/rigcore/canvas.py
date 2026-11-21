"""`rigcore.canvas` - the OpenHands/canvas app-server client: raw HTTP (`oh_get`/`oh_post`/`oh_patch`),
conversations, sandboxes, events and the event-text helpers (design section 3.1,
docs/research/2026-09-29-rig-core-module-design.md, step 07)."""
import json
import os
import re
import sys
import io
import time
import urllib.error

import requests

from rigcore import common as _common
import rigcore.common.backend as _backend
import rigcore.common.config as _config
import rigcore.common.confine as _confine
import rigcore.common.hooks as _hooks
import rigcore.common.i18n as _i18n
import rigcore.common.places as _places
import rigcore.common.settings as _settings
import rigcore.common.text as _text
import rigcore.common.treekeep as _treekeep


class CanvasUnavailable(RuntimeError):
    """The canvas did not answer (refused, timed out, reset) or answered 5xx.

    Measured 2026-10-03..10 on 109: goal-watch.service failed 15 times with a plain traceback from this
    layer - 5 ConnectionError (agent-canvas restarting), 9 "500 No space left on device" / "502 socket
    hang up" - although the unit runs on a timer and the next pass retries. A RuntimeError subclass, so
    every existing `except Exception` / `except RuntimeError` keeps working; 4xx stay a plain
    RuntimeError (our bad request - a programming error that must stay loud)."""


def skip_pass_on_outage():
    """For a timer-driven script: an unreachable canvas ends the pass with ONE line and exit 0.

    Installed as `sys.excepthook` so a flat script needs no re-indent; any other exception still goes
    to the default hook (traceback, exit 1, OnFailure)."""
    default = sys.excepthook
    def hook(kind, exc, tb):
        if issubclass(kind, CanvasUnavailable):
            print("canvas unavailable, pass skipped:", str(exc)[:160], flush=True)
            os._exit(0)
        default(kind, exc, tb)
    sys.excepthook = hook


def _send(method, url, what, **kw):
    """The one place a canvas request leaves: transport failures and 5xx become CanvasUnavailable."""
    try:
        r = getattr(requests, method)(url, **kw)
    except (requests.exceptions.ConnectionError, requests.exceptions.Timeout) as e:
        raise CanvasUnavailable("%s -> %s" % (what, type(e).__name__)) from e
    return r


def _fail(r, what, limit):
    """Not-ok answer -> exception; the body names the offending parameter, a bare code is useless."""
    cls = CanvasUnavailable if r.status_code >= 500 else RuntimeError
    raise cls("%s -> %s %s" % (what, r.status_code, r.text[:limit]))


def is_room_key(key):
    return str(key or "").startswith(_config.ROOM_CHAT + ":")


def oh_headers():
    """Canvas wants the session key on every call; the app server takes none."""
    return {"X-Session-API-Key": _backend.oh_key()} if _backend.oh_key() else {}


def oh_patch(path, body):
    """A PATCH to the canvas API: a conversation's tags live exactly here."""
    r = _send("patch", _backend.api_base() + path, "PATCH " + path, json=body, timeout=40, headers=oh_headers())
    if r.status_code >= 300:
        _fail(r, "PATCH " + path, 200)
    try:
        return r.json()
    except Exception:                                            # noqa: BLE001
        return {}


def oh_get(endpoint, **params):
    """endpoint, not path: several API calls take their own `path` query parameter.

    A busy canvas (a long model call) sometimes answers slower than the timeout, and then reading the events
    turned into "there are no events" — that is, into a silent loss of a piece of the conversation. One retry
    with more patience is cheaper than a lost conclusion.
    """
    url, what = _backend.api_base() + endpoint, "GET " + endpoint
    try:
        r = _send("get", url, what, params=params or None, timeout=40, headers=oh_headers())
    except CanvasUnavailable as e:
        if not isinstance(e.__cause__, requests.exceptions.Timeout):
            raise
        r = _send("get", url, what, params=params or None, timeout=120, headers=oh_headers())
    if not r.ok:
        _fail(r, what, 300)
    return r.json() if r.text.strip() else {}


def oh_post(path, body, timeout=60):
    """`timeout` (seconds, a fraction too) bounds the HTTP call: a caller with a deadline of its own passes what is left of it."""
    r = _send("post", _backend.api_base() + path, "POST " + path, json=body, timeout=timeout, headers=oh_headers())
    if not r.ok:
        _fail(r, "POST " + path, 300)
    return r.json() if r.text.strip() else {}


def request(method, endpoint, *, timeout, body=None, params=None, headers=None):
    """The one door for a raw canvas call whose caller keeps its own handling: returns the `requests.Response`.

    Unlike `oh_get`/`oh_post`/`oh_patch` it raises on NO status and converts NO transport error: a caller that
    reads `status_code` itself (404 = gone, 422 = absent, `< 300` = done) or that catches `requests` exceptions
    keeps exactly that. `headers` are merged over `oh_headers()`. `method` is a `requests` verb name, looked up
    at call time."""
    kw = {"headers": dict(oh_headers(), **(headers or {})), "timeout": timeout}
    if body is not None:
        kw["json"] = body
    if params is not None:
        kw["params"] = params
    return getattr(requests, method)(_backend.api_base() + endpoint, **kw)


def status_or_raise(response):
    """For a caller that used to read `urlopen(...).status` (urllib raised on 4xx/5xx): the status code
    below 400, else the `urllib.error.HTTPError` such a caller already catches (`.code`)."""
    if response.status_code < 400:
        return response.status_code
    raise urllib.error.HTTPError(getattr(response, "url", ""), response.status_code, str(getattr(response, "reason", "") or ""),
                                 getattr(response, "headers", None), io.BytesIO(getattr(response, "content", b"") or b""))


def conversations(limit=10):
    """App conversations, newest first, cached briefly: the loop asks for this constantly. `limit=None` is EVERY room (`places.every_room`,
    page after page): a reader that needs all rooms (admission, the sweeps, adoption, a lookup by id) asks that. A number is one page of at
    most 100, for a reader that wants only the newest or the running rooms."""
    path = "/conversations/search"
    if limit is None:
        return _common.cached("app:every", 10, lambda: _places.every_room(lambda params: oh_get(path, **params)))
    return _common.cached("app:%d" % limit, 10,
                  lambda: (oh_get(path, limit=limit).get("items") or []))


def sb_message_count(sb, raw_id):
    """How many actual messages a sandbox conversation holds.

    Event count alone is misleading: an app-level wrapper carries state updates and nothing
    else, which still counts as events.
    """
    try:
        d = sb_get(sb, "/%s/events/search" % raw_id, limit=MAX_EVENT_LIMIT,
                   kind__eq="MessageEvent", sort_order="TIMESTAMP")
        return len(d.get("items") or [])
    except Exception:
        return 0


def resolve_agent_cid(app_conv):
    """Sandbox-side conversation id holding this app conversation's history.

    An app conversation and the agent conversation running it are separate records with no
    link between them, and both hold messages: the wrapper gets whatever is sent through the
    app API, the agent conversation gets the actual exchange. So compare candidates by how
    many messages each holds and take the richest — a single-record test cannot distinguish
    them, since neither is empty.
    """
    app_id = (app_conv.get("id") or "").replace("-", "")
    if not app_id:
        return None
    if app_id in _RESOLVED:
        return _RESOLVED[app_id]

    created = app_conv.get("created_at") or ""
    scored = []
    for c in sandbox_conversations():
        if c["id"] != app_id:
            title = c.get("title") or ""
            if title.startswith("\U0001f454"):      # 👔 — a sub-agent's own conversation
                continue
            ts = c.get("created_at") or ""
            # the agent conversation is created seconds after its wrapper, same day
            if not created or not ts or ts < created or ts[:10] != created[:10]:
                continue
        n = sb_message_count(c["sb"], c["raw_id"])
        if n:
            scored.append((-n, c.get("created_at") or "", c["id"]))

    result = sorted(scored)[0][2] if scored else app_id
    _RESOLVED[app_id] = result
    return result


def orphan_conversations():
    """Sandbox conversations that no app conversation claims: deleted, or lost from the
    app index. Not shown by default — they are indistinguishable from live ones there."""
    claimed = set()
    for c in conversations(50):
        claimed.add((c.get("id") or "").replace("-", ""))
        r = resolve_agent_cid(c)
        if r:
            claimed.add(r)
    out = []
    for c in sandbox_conversations():
        if c["id"] in claimed:
            continue
        if (c.get("title") or "").startswith("\U0001f454"):
            continue
        if sb_message_count(c["sb"], c["raw_id"]) == 0:
            continue      # empty shells are noise, not lost work
        out.append(c)
    out.sort(key=lambda c: c.get("created_at") or "", reverse=True)
    return out


def all_conversations(limit=20):
    """Conversations that exist, i.e. what the app server lists — annotated with the
    sandbox id that holds their events."""
    out = []
    for c in conversations(limit):
        c = dict(c)
        c["agent_cid"] = resolve_agent_cid(c)
        out.append(c)
    return out


def find_conversation(prefix):
    prefix = prefix.replace("-", "")
    for c in conversations(None):                              # an id the person typed: any room, not only the newest page
        if (c.get("id") or "").replace("-", "").startswith(prefix):
            return dict(c, agent_cid=resolve_agent_cid(c))
    for c in all_conversations(50):
        if (c.get("id") or "").startswith(prefix) or (c.get("agent_cid") or "").startswith(prefix):
            return c
    # an explicit id still reaches an orphan: the user asked for it by name
    for c in orphan_conversations():
        if c["id"].startswith(prefix):
            return {"id": c["id"], "agent_cid": c["id"], "title": c["title"],
                    "execution_status": c.get("execution_status"), "orphan": True}
    return None


def project_shape(names):
    """What the named projects are made of: php, js, e2e - and `deploy` when it asked to be one.

    `deploy` is published for a project carrying a `.rig/deploy` declaration in its own repository.
    It is not a fact about the code like the other three; it is the project saying it is meant to be
    served, and it is the only thing that buys `serverkit` back in `pick_profile` below.

    Read from the file `project-shapes` publishes on the host: this container has no project files mounted, and
    guessing from the name would be worse than admitting we do not know.
    """
    try:
        with open(_config.SHAPES_FILE, encoding="utf-8") as fh:
            published = json.load(fh) or {}
    except (OSError, ValueError):
        return set()
    shape = set()
    for name in names or []:
        for kind in published.get(name) or []:
            shape.add(kind)
    return shape


def mcp_alive(spec):
    """Whether this MCP server answers an initialize handshake right now.

    Checked before creating a conversation because the agent-server lists tools from every configured server
    first: one unreachable endpoint turns into a 500 and no conversation at all.
    """
    url = (spec or {}).get("url") if isinstance(spec, dict) else None
    if not url:
        return True                                # nothing to probe — assume the SDK knows what to do
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize",
                       "params": {"protocolVersion": "2024-11-05", "capabilities": {},
                                  "clientInfo": {"name": "bridge-probe", "version": "1"}}})
    try:
        r = requests.post(url, data=body, timeout=MCP_PROBE_TIMEOUT,
                          headers={"Content-Type": "application/json",
                                   "Accept": "application/json, text/event-stream"})
        return r.status_code < 500
    except Exception:                              # noqa: BLE001 - unreachable is the answer we wanted
        return False


def body_unknown_keys(body):
    """Name the keys the server does not declare. Empty means either all are familiar, or the schema was not obtained.

    The server publishes the schema of the conversation-creation request, so our inventions can be caught here
    rather than catching a 422 in the middle of a task. We only name them: the schema grows too, and dropping a
    key the server accepts but does not advertise is worse than a line in the log.
    """
    if _SCHEMA_TOLD:
        return []
    _SCHEMA_TOLD.append(True)
    # The request's contract is in the openapi (`StartConversationRequest`), not in the description of the
    # settings form: what I first took for the schema describes sections of the interface.
    try:
        root = _backend.api_base().rsplit("/api", 1)[0]
        spec = requests.get(root + "/openapi.json", timeout=30).json()
        got = ((spec.get("components") or {}).get("schemas") or {}).get("StartConversationRequest") or {}
    except Exception as e:                                        # noqa: BLE001
        _common.log("schema:", "not given: %s" % str(e)[:80])
        return []
    known = set()
    def collect(node, depth=0):
        if depth > 3 or not isinstance(node, dict):
            return
        props = node.get("properties")
        if isinstance(props, dict):
            known.update(props.keys())
        for key in ("anyOf", "allOf", "oneOf"):
            for part in (node.get(key) or []):
                collect(part, depth + 1)
        for part in (node.get("$defs") or {}).values():
            collect(part, depth + 1)
    collect(got)
    if not known:
        _common.log("schema:", "empty - skipping the check")
        return []
    unknown = sorted(k for k in (body or {}) if k not in known)
    if unknown:
        _common.log("schema:", "the server does not declare: %s" % ", ".join(unknown))
    else:
        _common.log("schema:", "all %d request fields are known to the server" % len(body or {}))
    return unknown


def span_name(project):
    """A trace label the canvas will accept. Its alphabet is narrower than our project names.

    Measured live 2026-09-13: `task:libs/@foundation` and `task:libs@foundation` are both refused with
    `422 value_error` on `["body","observability_span_name"]`, and the whole create goes with them;
    `task:libs-foundation` and `task:kontrl` pass. That is every project under `libs/` or `components/`
    - seven of eleven - unable to get a room at all, on either dispatch path, with a 422 that names a
    tracing field instead of the project. Found by asking for an independent reviewer over a
    `libs/@foundation` branch while wiring rig-panel-34 clause (c).

    The field only labels the canvas's own traces, so a cleaned label keeps what it is for and a
    refused conversation keeps nothing. `-` is the separator `rig_branch_name` already puts in the
    same names.
    """
    clean = re.sub(r"[^A-Za-z0-9_.-]+", "-", str(project or "")).strip("-") or "no-project"
    return ("task:%s" % clean)[:80]


def is_own_echo(text):
    """Whether this is our own message that came back from a conversation as an event."""
    body = " ".join(str(text or "").split())[:200]
    if not body:
        return False
    when = _SENT_FROM_CHAT.get(body)
    return bool(when) and (time.time() - when) <= _config.ECHO_WINDOW


def send_message(cid, text):
    if not cid or str(cid).lower() in ("none", "null"):
        # the id is missing, not malformed: saying so here keeps every caller from having to
        raise RuntimeError("this topic is not bound to a conversation yet")
    if _backend.is_canvas():
        # run:true makes the agent act on it, rather than only appending to the history
        return oh_post("/conversations/%s/events" % cid,
                       {"role": "user", "content": [{"type": "text", "text": text}],
                        "run": True})
    return oh_post("/app-conversations/%s/send-message" % cid,
                   {"content": [{"type": "text", "text": text}]})


def events_target(cid):
    """The id whose events should be read for this conversation.

    Canvas has no wrapper/agent split — the conversation you talk to is the one holding the events —
    so the id passes through unchanged, dashes included, because its URLs use that form.
    """
    if _backend.is_canvas():
        return cid
    plain = (cid or "").replace("-", "")
    if plain in _RESOLVED:
        return _RESOLVED[plain]
    for c in conversations(50):
        if (c.get("id") or "").replace("-", "") == plain:
            return resolve_agent_cid(c) or plain
    return plain      # already an agent conversation, e.g. from /orphans


def _newer_than(events, since):
    """Strictly newer than the watermark; timestamp__gte is inclusive."""
    if not since:
        return events
    return [e for e in events if (e.get("timestamp") or "") > since]


def fetch_events(cid, since=None, kinds=None, limit=100):
    """Events for a conversation, chronological, read from the newest end.

    Reading ascending with a cap could never reach the end of a long conversation, so the
    watermark never advanced and the same events were delivered on every cycle.
    """
    cid = events_target(cid)
    # A late answer is not an answer: the next cycle will ask again anyway. Forty seconds of waiting only
    # multiplied the simultaneous requests and slowed the server down, until the chat fell silent.
    params = {"limit": min(int(limit), MAX_EVENT_LIMIT), "sort_order": "TIMESTAMP_DESC"}
    if since:
        params["timestamp__gte"] = since
    if kinds and len(kinds) == 1:
        params["kind__eq"] = kinds[0]
    # A read with a watermark is bounded by the watermark itself, so a page limit here is redundant: it cut
    # streaming reads short, and during a burst the middle never reached the chat.
    cap_pages = _config.EVENT_PAGES if not since else max(_config.EVENT_PAGES, 40)
    cap_window = _config.EVENT_WINDOW if not since else max(_config.EVENT_WINDOW, 4000)
    out, page, walked = [], None, 0
    while True:
        if page:
            params["page_id"] = page
        try:
            d = oh_get("/conversations/%s/events/search" % cid, **params)
        except Exception as e:                                    # noqa: BLE001
            if "404" in str(e) or "not found" in str(e).lower():
                # rig-core-2026-09-29-step-07: the one upward call edge the design's section 3.2 names
                # outside Telegram. `room` (L4) registers the real function at import once it moves
                # (step 10); until then bridge.py registers its own `conversation_gone` (still there).
                _hooks.on_conversation_gone(cid)
                return []
            raise
        batch = d.get("items") or []
        out.extend(batch)
        walked += 1
        page = d.get("next_page_id")
        # newest-first: a page that reaches the watermark has nothing newer left behind it
        if since and batch and (batch[-1].get("timestamp") or "") <= since:
            break
        if not page or len(out) >= cap_window:
            break
        if walked >= cap_pages:
            # If we truncated, we say so. We already have the newest; older than this bound we have not seen.
            mark = str(cid)[:8] + str(kinds or [])
            when = _PAGE_TOLD.get(mark) or 0
            if time.time() - when > PAGE_TOLD_TTL_S:
                _PAGE_TOLD[mark] = time.time()
                _common.log("events:", "%s: stopped at %d pages (%s), did not look at anything older"
                    % (str(cid)[:8], walked, ",".join(kinds or ["all"])))
            break
    out.sort(key=lambda e: e.get("timestamp") or "")
    # fetch-events-filters-kinds-itself: the canvas ignores `kind__eq` (2026-09-27, room c40bb95f: asked for
    # MessageEvent, got every kind), so the filter is ours for one kind too - not only for several.
    if kinds:
        out = [e for e in out if e.get("kind") in kinds]
    if not out:
        # the app server only indexes conversations it started; the sandbox has the rest
        try:
            sb = sandbox_events(cid, since=since, limit=limit)
        except Exception as e:
            _common.log("sandbox events:", str(e)[:140])
            sb = []
        if kinds:
            sb = [e for e in sb if e.get("kind") in kinds]
        out = sb
    return out


ROOM_STEP_TIMEOUT_S = 5       # the start gate reads this for every silent room, one after another: a slow canvas must not stall it
ROOM_STEP_TTL_S = 60
ROOM_STEP_DOWN_S = 30         # after one failed read the others are not tried for this long: the answer is "unknown" at once
_STEP_DOWN = [0.0]


def room_step(cid, created=""):
    """Epoch of a room's last activity (`places.last_step` of its newest events: the rig's own tag writes do not count), None when
    the canvas would not answer (the age is then unknown and the room holds). One page, newest first (a hundred events cover the
    tag writes the rig piles on top of a silent room), read with a short timeout and NO retry (`oh_get` waits 40 s, then 120 s),
    cached a minute per room - None included, so a slow canvas is asked once a minute, not once per start. After a failed read
    the rest are not tried for `ROOM_STEP_DOWN_S`."""
    def read():
        if time.time() < _STEP_DOWN[0]:
            return None
        what = "GET events of " + str(cid)[:8]
        try:
            r = _send("get", _backend.api_base() + "/conversations/%s/events/search" % events_target(cid), what,
                      params={"limit": 100, "sort_order": "TIMESTAMP_DESC"}, timeout=ROOM_STEP_TIMEOUT_S, headers=oh_headers())
            if not r.ok:
                raise ValueError(r.status_code)
            got = r.json() if r.text.strip() else {}
        except Exception:                                         # noqa: BLE001
            _STEP_DOWN[0] = time.time() + ROOM_STEP_DOWN_S
            return None
        return _places.last_step((got or {}).get("items") if isinstance(got, dict) else got, created)
    return _common.cached("room_step:" + str(cid), ROOM_STEP_TTL_S, read)


def canvas_sb():
    """Canvas as a single synthetic sandbox, so every sandbox-shaped helper works unchanged."""
    return {"base": _backend.oh_base(), "key": _backend.oh_key()}


def sandboxes():
    """Sandbox API endpoints, discovered from the app conversations that own them.

    Each app conversation carries conversation_url (the sandbox, on a per-sandbox port)
    and session_api_key. Ports change whenever a sandbox is recreated, so this is
    rediscovered rather than configured, and cached briefly."""
    if _backend.is_canvas():
        return [canvas_sb()]
    if time.time() - _SANDBOX_CACHE["at"] < 60 and _SANDBOX_CACHE["value"]:
        return _SANDBOX_CACHE["value"]
    found, seen = [], set()
    for c in conversations(50):
        url, key = c.get("conversation_url"), c.get("session_api_key")
        if not url or not key:
            continue
        m = re.match(r"^(https?://[^/]+)", url)
        if not m:
            continue
        base = m.group(1)
        # the URL is written from inside the app container; reach it over the LAN
        host = re.match(r"^https?://([^:/]+)", _backend.oh_base()).group(1)
        base = re.sub(r"^(https?://)[^:/]+", r"\g<1>" + host, base)
        if base in seen:
            continue
        seen.add(base)
        found.append({"base": base, "key": key})
    _SANDBOX_CACHE.update({"at": time.time(), "value": found})
    return found


def sb_get(conv, path, **params):
    """Accepts a sandbox endpoint or a conversation record holding one."""
    sb = conv.get("sb", conv)
    r = _send("get", sb["base"] + "/api/conversations" + path, "sandbox GET " + path, params=params or None,
              headers={"X-Session-API-Key": sb["key"]}, timeout=40)
    if not r.ok:
        _fail(r, "sandbox GET " + path, 200)
    return r.json() if r.text.strip() else {}


def sandbox_conversations():
    """Conversations the sandboxes know about, cached: rebuilt twelve times per cycle before."""
    return _common.cached("sbconv", 20, _sandbox_conversations_uncached)


def _sandbox_conversations_uncached():
    out = []
    for sb in sandboxes():
        try:
            items = sb_get(sb, "/search", limit=50).get("items") or []
        except Exception as e:
            _common.log("sandbox list:", str(e)[:120])
            continue
        for c in items:
            cid = (c.get("id") or "").replace("-", "")
            out.append({"id": cid, "raw_id": c.get("id"), "title": c.get("title") or "",
                        "execution_status": c.get("execution_status"),
                        # needed to pair an app conversation with its agent one
                        "created_at": c.get("created_at"), "updated_at": c.get("updated_at"),
                        "sb": sb})
    return out


def sandbox_events(cid, since=None, limit=None):
    """Events for a conversation from whichever sandbox holds it."""
    for c in sandbox_conversations():
        if c["id"] != cid.replace("-", ""):
            continue
        params = {"limit": min(int(limit or MAX_EVENT_LIMIT), MAX_EVENT_LIMIT),
                  "sort_order": "TIMESTAMP_DESC"}
        if since:
            params["timestamp__gte"] = since
        out, page = [], None
        while True:
            if page:
                params["page_id"] = page
            d = sb_get(c["sb"], "/%s/events/search" % c["raw_id"], **params)
            batch = d.get("items") or []
            out.extend(batch)
            page = d.get("next_page_id")
            if since and batch and (batch[-1].get("timestamp") or "") <= since:
                break
            if not page or len(out) >= _config.EVENT_WINDOW:
                break
        out.sort(key=lambda e: e.get("timestamp") or "")
        return out
    return []


def message_text(ev):
    msg = ev.get("llm_message") or {}
    parts = []
    for c in (msg.get("content") or []):
        if isinstance(c, dict) and c.get("type") == "text" and c.get("text"):
            parts.append(c["text"])
    return "\n".join(parts).strip()


def collapse_tools(lines):
    """Fold a run of tool calls into one line naming what was used.

    A single agent turn can open a dozen files; listing each one drowns the answer
    and, in a forum topic, arrives as a dozen replies to the topic header."""
    tools = [x for x in lines if x.startswith("⚙️")]
    rest = [x for x in lines if not x.startswith("⚙️")]
    if _config.TOOL_MODE == "off" or not tools:
        return rest
    if _config.TOOL_MODE == "all" or len(tools) <= 2:
        return lines
    names = {}
    for t in tools:
        name = t.replace("⚙️ інструмент ", "").split(":")[0].strip() or "?"
        names[name] = names.get(name, 0) + 1
    parts = ["%s×%d" % (k, v) if v > 1 else k
             for k, v in sorted(names.items(), key=lambda kv: -kv[1])]
    return [_i18n.t("canvas.tools_collapsed", n=len(tools), parts=", ".join(parts))] + rest


def delta_text(ev):
    """Text carried by a StreamingDeltaEvent, wherever this build puts it."""
    for key in ("delta", "content", "text"):
        v = ev.get(key)
        if isinstance(v, str) and v:
            return v
        if isinstance(v, list):
            out = "".join(c.get("text", "") for c in v if isinstance(c, dict))
            if out:
                return out
    d = ev.get("llm_message") or {}
    if isinstance(d, dict):
        for c in (d.get("content") or []):
            if isinstance(c, dict) and c.get("text"):
                return c["text"]
    return ""


def think_only(ev):
    """An agent step that produced reasoning and no visible text."""
    if ev.get("kind") != "MessageEvent" or ev.get("source") != "agent":
        return False
    msg = ev.get("llm_message") or {}
    if not (msg.get("reasoning_content") or "").strip():
        return False
    return not message_text(ev).strip()


def tool_summary(ev):
    """One short line describing what a tool call did, or None to skip it."""
    action = ev.get("action") or {}
    tool = (ev.get("tool_name") or action.get("kind") or "").lower()
    args = ev.get("arguments") or action or {}
    if not isinstance(args, dict):
        args = {}

    def base(path):
        return str(path or "").rstrip("/").split("/")[-1] or str(path or "")

    if "file_editor" in tool or "str_replace" in tool:
        op = str(args.get("command") or "").lower()
        name = base(args.get("path") or args.get("file_path"))
        verbs = {"view": "canvas.tool_file_view", "create": "canvas.tool_file_create", "str_replace": "canvas.tool_file_change",
                 "insert": "canvas.tool_file_change", "append": "canvas.tool_file_append", "undo_edit": "canvas.tool_file_undo"}
        return _i18n.t(verbs.get(op, "canvas.tool_file_open"), name=name or _i18n.t("canvas.tool_file_default"))

    if "terminal" in tool or "bash" in tool or "execute" in tool:
        cmd = re.sub(r"\s+", " ", str(args.get("command") or "")).strip()
        if not cmd:
            return _i18n.t("canvas.tool_run_command")
        # "cd /workspace/kontrl && grep …" reads better as just "grep …"
        cmd = re.sub(r"^cd\s+\S+\s*&&\s*", "", cmd).replace(_config.CANVAS_PROJECT_ROOT + "/", "")
        return _i18n.t("canvas.tool_run", cmd=_text.trim_words(cmd, 100))

    if "task_tracker" in tool or "task_list" in tool:
        return _i18n.t("canvas.tool_tracker")

    if "browser" in tool:
        target = args.get("url") or args.get("selector") or args.get("text") or ""
        return _i18n.t("canvas.tool_browser_open", target=_text.trim_words(str(target), 90)) if target else _i18n.t("canvas.tool_browser_look")

    if "invoke_skill" in tool or tool == "skill":
        return _i18n.t("canvas.tool_skill", name=args.get("name") or "")

    if "switch_llm" in tool:
        return _i18n.t("canvas.tool_switch", name=args.get("profile_name") or args.get("profile") or "")

    if tool.startswith("serverkit"):
        app = args.get("app") or args.get("name") or ""
        what = tool.replace("serverkit_", "").replace("_", " ")
        return ("ServerKit: %s %s" % (what, app)).strip()

    if "websearch" in tool or "search" in tool:
        return _i18n.t("canvas.tool_search", query=_text.trim_words(str(args.get("query") or args.get("q") or ""), 90))

    if "context7" in tool or "docs" in tool:
        return _i18n.t("canvas.tool_docs", library=_text.trim_words(
            str(args.get("library") or args.get("libraryName") or ""), 70))

    if tool in ("think", "reasoning"):
        return None

    hint = args.get("command") or args.get("path") or args.get("query") or ""
    return ("%s %s" % (tool or _i18n.t("canvas.tool_default"), str(hint)[:60])).strip()


def event_thought(ev, with_kind=False):
    """The agent's narration for one step, and whether it is narration or internal monologue.

    The distinction matters for display: `thought` is what the agent writes *for the reader* — the GUI
    shows it above the tool call — so trimming it loses something the user was meant to see.
    `reasoning_content` is the monologue behind it, measured up to 1290 characters, and does need a cap.
    A `think` step has neither and carries its point in `summary`.
    """
    def out(text, kind):
        # We clean here rather than at the places of display: the narration goes both into the tools card and
        # into the "💭 thinking" line, and it is into that one that the model writes calls as text.
        text = _hooks.get_transport().clean_markup(text) if isinstance(text, str) else text
        return (text or "", kind) if with_kind else (text or "")

    raw = ev.get("thought")
    if isinstance(raw, list):
        parts = [p.get("text") for p in raw if isinstance(p, dict) and (p.get("text") or "").strip()]
        if parts:
            return out(" ".join(parts), "narration")
    if isinstance(raw, str) and raw.strip():
        return out(raw, "narration")
    if (ev.get("tool_name") or "") == "think" and isinstance(ev.get("summary"), str):
        return out(ev["summary"], "narration")
    for v in (((ev.get("llm_message") or {}).get("reasoning_content")), ev.get("reasoning_content")):
        if isinstance(v, str) and v.strip():
            return out(v, "monologue")
    return out("", "")


def tasks_of_event(ev):
    """The task list a task_tracker action carries, as (mark, title) pairs."""
    if "task_tracker" not in (ev.get("tool_name") or "").lower():
        return []
    items = (ev.get("action") or {}).get("task_list") or []
    out = []
    for t in items:
        if isinstance(t, str):
            out.append(("•", t))
            continue
        if not isinstance(t, dict):
            continue
        title = t.get("title") or t.get("name") or t.get("task") or ""
        if title:
            out.append((MARKS.get(str(t.get("status") or "").lower(), "•"), title))
    return out


def sandbox_for(cid):
    """The sandbox record that actually holds this conversation's data.

    The app conversation's own record exists but is empty — events and metrics belong to the
    agent conversation it spawned — so the resolved id is tried first.
    """
    if _backend.is_canvas():
        return {"id": (cid or "").replace("-", ""), "raw_id": cid, "sb": canvas_sb()}
    target = cid.replace("-", "")
    resolved = None
    for c in all_conversations(50):
        if (c.get("id") or "").replace("-", "") == target:
            resolved = (c.get("agent_cid") or "").replace("-", "")
            break
    for want in ([resolved] if resolved and resolved != target else []) + [target]:
        for sc in sandbox_conversations():
            if sc["id"] == want:
                return sc
    return None


def sb_post(conv, path, body):
    """conv is a record from sandbox_conversations(); its endpoint is in ["sb"]."""
    sb = conv.get("sb", conv)
    r = _send("post", sb["base"] + "/api/conversations" + path, "sandbox POST " + path, json=body,
              headers={"X-Session-API-Key": sb["key"]}, timeout=40)
    if not r.ok:
        _fail(r, "sandbox POST " + path, 200)
    return r.json() if r.text.strip() else {}


def set_confirmation(cid, policy):
    """The request wrapper is undocumented here, so try the two plausible shapes."""
    sb = sandbox_for(cid)
    if not sb:
        raise RuntimeError("no sandbox found for this conversation")
    last = None
    for body in ({"policy": policy}, policy):
        try:
            return sb_post(sb, "/%s/confirmation_policy" % sb["raw_id"], body)
        except Exception as e:
            last = e
    raise last


def respond_confirmation(cid, accept, reason=""):
    sb = sandbox_for(cid)
    if not sb:
        raise RuntimeError("no sandbox found for this conversation")
    return sb_post(sb, "/%s/events/respond_to_confirmation" % sb["raw_id"],
                   {"accept": bool(accept), "reason": reason or ""})


def orphan_observation_id(evs):
    """The tool_call_id the SDK's cached view lost, when the last fatal error is its KeyError on it; else "".

    Measured 2026-10-05, room d26bb8f8: a confirmation answered after the conversation was reloaded from disk ran the action
    (ObservationEvent 01332) and the very next step died with `ConversationErrorEvent code=KeyError detail='call-...'`,
    `retryable: false`. The SDK's cold load had dropped the still-unanswered ActionEvent from its cached view, so the
    observation appended after it has no action there. The id is accepted only when an ObservationEvent on disk carries it.
    """
    for ev in reversed(evs or []):
        if ev.get("kind") == "ActionEvent":
            return ""
        if ev.get("kind") != "ConversationErrorEvent":
            continue
        call = str(ev.get("detail") or "").strip("'\" ")
        if ev.get("code") != "KeyError" or not call.startswith("call"):
            return ""
        for o in evs:
            if o.get("kind") in ("ObservationEvent", "UserRejectObservation") and o.get("tool_call_id") == call:
                return call
        return ""
    return ""


def rebuild_view(cid, evs):
    """Make the SDK re-derive its cached view from disk: POST /navigate to the newest event runs `state.rebuild_view()`
    with full enforcement, and the action and its observation, both on disk, match again."""
    sb = sandbox_for(cid)
    if not sb or not evs:
        return False
    sb_post(sb, "/%s/navigate" % sb["raw_id"], {"event_id": evs[-1]["id"]})
    return True


def conversation_status(cid):
    """Live execution status. Cached for one poll interval — it cannot change faster."""
    return _common.cached("status:" + cid, 3, lambda: _conversation_status_uncached(cid))


def _conversation_status_uncached(cid):
    sb = sandbox_for(cid)
    if not sb:
        return None
    try:
        return (sb_get(sb, "/" + sb["raw_id"]) or {}).get("execution_status")
    except Exception:
        return None


def pending_action(cid, evs=None):
    """Cached for 5 s when no events are passed in: within one cycle the answer is the same."""
    if evs is not None:
        return _pending_action_uncached(cid, evs)
    return _common.cached("pending:" + cid, 5, lambda: _pending_action_uncached(cid, None))


def _pending_event(cid, evs=None):
    """The newest ActionEvent: the one the room is waiting on, or {}."""
    if evs is None:
        evs = fetch_events(cid, kinds=["ActionEvent"], limit=25)
    evs = [e for e in evs if e.get("kind") == "ActionEvent"]
    return evs[-1] if evs else {}


CONFIRM_WAIT_S = 15 * 60       # an action the rule does not allow waits this long for the owner, then is refused
CONFIRM_REFUSAL = ("The rig refused this command: it is not a plain path command inside your own worktree, and nobody "
                   "confirmed it. Do the same work inside your worktree with plain commands (no heredoc, no python -c, "
                   "nothing under /tmp or another project), or use the run_* tools.")


def _waited_s(ev, now=None):
    """Seconds since the pending ActionEvent was written, or None when its time cannot be read (canvas times are UTC)."""
    import datetime as _dt
    raw = str(ev.get("timestamp") or "")
    try:
        at = _dt.datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return None
    if at.tzinfo is None:
        at = at.replace(tzinfo=_dt.timezone.utc)
    return (now if now is not None else time.time()) - at.timestamp()


_AUTO = {}                                                        # cid -> the ActionEvent id answered, so it is answered once


def auto_confirm(cid, evs=None):
    """Answer the action a room waits on when the rule allows it (rigcore.common.confine); the card note, or "".

    The ActionEvent's `security_risk` is the one the panel shows and the owner reads. No answer, or a failed one,
    returns "" and leaves the question to the owner exactly as before.
    """
    level = _settings.get("rooms.auto_confirm_up_to")
    if level == "none":
        return ""
    ev = _pending_event(cid, evs)
    sb = sandbox_for(cid) if ev and _AUTO.get(cid) != ev.get("id") else None
    if not sb:
        return ""
    working_dir = (sb_get(sb, "/" + sb["raw_id"]).get("workspace") or {}).get("working_dir") or ""
    ok, why = _confine.decide(level, ev.get("security_risk"), ev.get("action"), ev.get("tool_name"), working_dir)
    if not ok:
        waited = _waited_s(ev)
        if waited is None or waited < CONFIRM_WAIT_S:
            return ""                                                      # the owner's, for now
        # Nobody answered in time: refuse it, so the room goes on another way instead of holding its place for hours
        # (pie-js-40 waited a day on a `python3 -c` in its own tree, 2026-10-16). Refusing runs nothing.
        _AUTO[cid] = ev.get("id")
        respond_confirmation(cid, False, CONFIRM_REFUSAL)
        return _i18n.t("canvas.auto_refused", minutes=int(waited // 60), action=pending_action(cid, [ev])[0][:200])
    _AUTO[cid] = ev.get("id")
    respond_confirmation(cid, True)
    return _i18n.t("canvas.auto_allowed", why=why, action=pending_action(cid, [ev])[0][:200])


def _pending_action_uncached(cid, evs=None):
    """The action awaiting a decision, with the risk the MODEL wrote on it (`security_risk`). The pattern analyzer that
    actually stops the room does not write its verdict into the event, so a room can wait on a "LOW"."""
    ev = _pending_event(cid, evs)
    if not ev:
        return "", ""
    action = ev.get("action") if isinstance(ev.get("action"), dict) else {}
    name = ev.get("tool_name") or action.get("kind") or _i18n.t("canvas.action_default")
    # rig-panel-confirm: measured live (a scratch probe, `rm -rf /tmp/rig-confirm-probe-*`) - this
    # SDK build's own ActionEvent carries `arguments` as a JSON *string* (the raw tool call), not the
    # dict this used to assume; `isinstance(args, dict)` then failed silently and every brief came
    # back empty, on both the Telegram prompt and the panel row it now feeds. `action` is already a
    # proper dict with the same fields (`action.command` in that event) and is tried first for
    # exactly that reason; `arguments` is parsed only as a fallback, and only if it decodes.
    args = ev.get("arguments")
    if isinstance(args, str):
        try:
            args = json.loads(args)
        except (TypeError, ValueError):
            args = {}
    if not isinstance(args, dict):
        args = {}
    brief = ""
    for key in ("command", "path", "file_path", "url", "query", "content"):
        val = action.get(key) or args.get(key)
        if val:
            brief = re.sub(r"\s+", " ", str(val))[:300]
            break
    risk = ev.get("security_risk") or ""
    return ("%s%s" % (name, (": " + brief) if brief else "")), str(risk)


def clear_pending(key, chat_id, outcome=None):
    """Take the keyboard away; an offer that no longer applies is worse than none."""
    mid = _PENDING.pop(key, None)
    if not mid:
        return
    if mid == NO_MESSAGE:
        return                                                    # nothing was ever sent to edit
    if outcome:
        _hooks.get_transport().api("editMessageText", chat_id=chat_id, message_id=mid, text=outcome)
    else:
        _hooks.get_transport().api("editMessageReplyMarkup", chat_id=chat_id, message_id=mid,
           reply_markup={"inline_keyboard": []})


class McpSession:
    """One MCP streamable-http session, reusable for several tool calls.

    Playwright runs `--isolated`, so a session is a browser context: navigation in one session is invisible in the next.
    Anything that takes more than a single call — navigate then screenshot — has to share one.
    """

    def __init__(self, url, timeout=90):
        self.url = url
        self.timeout = timeout
        self.head = {"Content-Type": "application/json",
                     "Accept": "application/json, text/event-stream"}
        init = requests.post(url, headers=self.head, timeout=30, json={
            "jsonrpc": "2.0", "id": 1, "method": "initialize",
            "params": {"protocolVersion": "2024-11-05", "capabilities": {},
                       "clientInfo": {"name": "studio-bridge", "version": "1"}}})
        sid = init.headers.get("mcp-session-id")
        if not sid:
            raise RuntimeError("MCP did not return a session id: %s" % init.text[:160])
        self.head["mcp-session-id"] = sid
        requests.post(url, headers=self.head, timeout=20,
                      json={"jsonrpc": "2.0", "method": "notifications/initialized"})
        self._next_id = 2

    def call(self, tool, arguments):
        self._next_id += 1
        r = requests.post(self.url, headers=self.head, timeout=self.timeout, json={
            "jsonrpc": "2.0", "id": self._next_id, "method": "tools/call",
            "params": {"name": tool, "arguments": arguments}})
        payload = None
        for line in _text.utf8_body(r).splitlines():
            line = line[6:] if line.startswith("data: ") else line
            if line.strip().startswith("{"):
                payload = json.loads(line)
        if not payload:
            raise RuntimeError("empty MCP response")
        if payload.get("error"):
            raise RuntimeError(str(payload["error"])[:200])
        return payload.get("result") or {}


def track_run(key, status):
    """Remember when work started, so a completion can be judged worth reporting."""
    if status in ("running", "waiting_for_confirmation"):
        _RUN_SINCE.setdefault(key, time.time())
    elif status in ("finished", "error", "stuck"):
        pass          # keep it until report_finished has read it
    else:
        _RUN_SINCE.pop(key, None)


def turn_seconds(key):
    started = _RUN_SINCE.get(key)
    return (time.time() - started) if started else None


def sandbox_state(cid):
    """(sandbox_id, sandbox_status) for a conversation, from the app server's own record."""
    for c in conversations(None):
        if (c.get("id") or "").replace("-", "") == (cid or "").replace("-", ""):
            return c.get("sandbox_id"), (c.get("sandbox_status") or "").upper()
    return None, ""


def resume_sandbox(sandbox_id):
    """Wake a stopped sandbox. Without this a message typed now is simply lost."""
    if not sandbox_id:
        return False
    try:
        oh_post("/sandboxes/%s/resume" % sandbox_id, {})
        return True
    except Exception as e:
        _common.log("resume sandbox:", str(e)[:140])
        return False


def conversation_details(cid):
    """Everything worth showing about one conversation, from both servers."""
    out = {"id": cid}
    for c in conversations(50):
        if (c.get("id") or "").replace("-", "") == (cid or "").replace("-", ""):
            out.update({"title": _text.clean_title(c), "llm_model": c.get("llm_model"),
                        "execution_status": c.get("execution_status"),
                        "sandbox_status": (c.get("sandbox_status") or "").upper(),
                        "sandbox_id": c.get("sandbox_id"),
                        "created_at": c.get("created_at"),
                        "profile": c.get("launched_agent_profile"),
                        "agent_cid": None})
            break
    out["agent_cid"] = events_target(cid)
    sb = sandbox_for(cid)
    if sb:
        try:
            d = sb_get(sb, "/" + sb["raw_id"])
        except Exception:
            d = {}
        agent = d.get("agent") or {}
        llm = agent.get("llm") or {}
        out.update({
            "model": llm.get("model") or out.get("llm_model"),
            "base_url": llm.get("base_url"),
            "workspace": (d.get("workspace") or {}).get("working_dir"),
            "max_iterations": d.get("max_iterations"),
            "confirmation": (d.get("confirmation_policy") or {}).get("kind"),
            "security": (d.get("security_analyzer") or {}).get("kind"),
            "skills": (d.get("activated_knowledge_skills") or []),
            "invoked": (d.get("invoked_skills") or []),
            "agent_status": d.get("execution_status"),
        })
    return out


def event_summary(cid):
    """Counts by kind, so "what has it been doing" has an answer."""
    from collections import Counter
    evs = fetch_events(cid, kinds=list(INTERESTING))
    c = Counter(e.get("kind") for e in evs)
    msgs = [e for e in evs if e.get("kind") == "MessageEvent"]
    return {
        "messages": len(msgs),
        "mine": len([e for e in msgs if e.get("source") == "user"]),
        "agent": len([e for e in msgs if e.get("source") == "agent"]),
        "tools": c.get("ActionEvent", 0),
        "errors": c.get("AgentErrorEvent", 0) + c.get("ConversationErrorEvent", 0)
                  + c.get("ServerErrorEvent", 0),
        "last": max([e.get("timestamp") or "" for e in evs] or [""]),
    }


def agent_control(cid, action):
    """pause / resume / stop / interrupt on the sandbox that runs the conversation. A caller that leaves the room paused says who and why
    with `records.note_pause`: this call does not know."""
    sb = sandbox_for(cid)
    if not sb:
        raise RuntimeError("no sandbox found for this conversation")
    paths = {"pause": ["/%s/pause"], "resume": ["/%s/goal/resume"],
             # rig-canvas-2026-09-21: `interrupt` on its own, without the `/goal/stop` that "stop"
             # pairs it with. Measured against a disposable room that day: `/pause` answers
             # `{"success": true}`, writes a PauseEvent and leaves the status at `running`, while
             # `/interrupt` moves it to `paused` in 0.1 s. Reviving a wedged room needs that one -
             # and needs it *not* to end the room's goal loop on the way past, which is why this is
             # its own action rather than a reuse of "stop".
             "interrupt": ["/%s/interrupt"],
             "stop": ["/%s/interrupt", "/%s/goal/stop"]}[action]
    last, ok = None, False
    for tpl in paths:
        try:
            sb_post(sb, tpl % sb["raw_id"], {})
            ok = True
        except Exception as e:
            last = e
    if not ok and last:
        raise last
    return True


def child_room_ids(cid):
    """The ids of the rooms that are children of `cid` right now (`places.child_rooms` over the canvas's own list and the room's
    working directory). A list or a room the canvas will not answer for gives none: stopping `cid` itself is never blocked on it."""
    try:
        info = oh_get("/conversations/%s" % cid) or {}
        where = str((info.get("workspace") or {}).get("working_dir") or "")
        if (info.get("tags") or {}).get("reviewof"):
            where = ""                                            # a reviewer has no tree of its own: the one it stands in is its subject's
        listed = _places.every_room(lambda params: oh_get("/conversations/search", **params))
    except Exception as e:                                        # noqa: BLE001
        _common.log("stop:", "%s: its child rooms not listed - %s" % (str(cid)[:8], str(e)[:100]))
        return []
    return _places.child_rooms(cid, listed, where)


def stop_before_removal(cid, wait_s=10.0, children=True, who=""):
    """Stop room `cid`, then wait (up to `wait_s`) until the canvas no longer shows it running. True when it is stopped or
    the canvas does not know it. EVERY path that removes a room's tree calls this first: a conversation whose
    `working_dir` is deleted under it fails every hook open and falls back to the project's canonical tree (2026-10-14,
    2026-10-12). The stop is a request, not a fact (`/interrupt` and `/goal/stop` are not synchronous), so it is read back;
    a room that will not stop is reported False and the caller decides - it never waits longer than `wait_s`.

    The room's CHILD rooms (`places.child_rooms`: its reviewers and resolvers, anything working inside its tree) are stopped
    first, the same way, and a child that will not stop makes the answer False (2026-10-14: the reviewer of an abandoned room
    went on 40 minutes and ran in the canonical tree). `children=False` stops only `cid` (the recursion's own call).

    rig-room-2026-10-19: `who` names the remover. A room the canvas still knows is said in one `tree-removal:` line BEFORE the stop
    (what it was doing when its tree was taken), and a caller whose answer is False KEEPS the tree: a room that is still running
    after the stop is exactly the one whose directory must not disappear."""
    cid = str(cid or "")
    if not cid:
        return True
    if children:
        every = True
        for child in child_room_ids(cid):
            if not stop_before_removal(child, wait_s=wait_s, children=False, who=who):
                every = False
        return stop_before_removal(cid, wait_s=wait_s, children=False, who=who) and every
    try:
        seen = str((oh_get("/conversations/%s" % cid) or {}).get("execution_status") or "")
        _common.log(_treekeep.PREFIX, _treekeep.removal_text(who or "a remover", cid, seen, "its worktree", "stopped first, then removed"))
    except Exception:                                             # noqa: BLE001 - an unknown room has no tree a conversation references
        pass
    try:
        agent_control(cid, "stop")
    except Exception as e:                                        # noqa: BLE001 - no sandbox for it: nothing runs there
        _common.log("stop:", "%s: not stopped before its tree goes - %s" % (cid[:8], str(e)[:100]))
    deadline = time.time() + float(wait_s)
    while True:
        try:
            seen = str((oh_get("/conversations/%s" % cid) or {}).get("execution_status") or "").lower()
        except Exception as e:                                    # noqa: BLE001
            return "404" in str(e) or "not found" in str(e).lower()
        if seen not in _places.LANE_STATES:
            return True
        if time.time() >= deadline:
            _common.log("stop:", "%s: still %s %.0f s after the stop" % (cid[:8], seen, float(wait_s)))
            return False
        time.sleep(1.0)


def canvas_run(cid):
    """Resume a stopped/errored/idle room from wherever it left off - no prior user message needed.

    Not the same thing as `agent_control(cid, "resume")`'s `/goal/resume`: that continues a goal-loop
    that is already live, mid-run. This calls Canvas's own top-level `POST /api/conversations/{cid}/run`
    instead - the same request review-server's panel makes for its "run" button
    (`devtools-stacks/host-scripts/review-server`, `action == "run"`) - which (re)starts execution on a
    room with none in flight, whether or not that room ever held a user message.

    That is what a:retry needs for any room the panel or `room-outcome-audit` dispatched:
    `dispatch_task` deliberately sends no opening message (see its own comment there), so
    `last_user_text()` always comes back empty for those rooms and there is nothing to resend. Confirmed
    live against room bf4308ff: `GET /api/conversations/{cid}/events/search?kind=MessageEvent` returned
    zero events even though the room had run and errored.
    """
    return oh_post("/conversations/%s/run" % cid, {})


def conversation_cost(cid):
    """accumulated_cost and token usage. Cached: only read for a report, never for logic."""
    return _common.cached("cost:" + cid, 30, lambda: _conversation_cost_uncached(cid))


def _conversation_cost_uncached(cid):
    sb = sandbox_for(cid)
    if not sb:
        return None
    try:
        d = sb_get(sb, "/" + sb["raw_id"])
    except Exception as e:
        _common.log("cost:", str(e)[:120])
        return None
    usage = ((d.get("stats") or {}).get("usage_to_metrics") or {})
    out = []
    for who, m in usage.items():
        tok = m.get("accumulated_token_usage") or {}
        out.append({"who": who, "model": m.get("model_name"),
                    "cost": m.get("accumulated_cost"),
                    "prompt": tok.get("prompt_tokens"), "completion": tok.get("completion_tokens"),
                    "cache_read": tok.get("cache_read_tokens")})
    return out


# -- module state and tables this module reads, moved here from bridge.py (a name used by shared code lives with the shared code; bridge.py gets it back through the star import)
INTERESTING = ("MessageEvent", "ActionEvent", "ObservationEvent", "AgentErrorEvent",
               "CondensationSummaryEvent", "StreamingDeltaEvent",
               "ConversationErrorEvent", "ServerErrorEvent", "UserRejectObservation",
               "PauseEvent", "InterruptEvent")
MAX_EVENT_LIMIT = 100      # the API rejects anything larger with a 422
_RESOLVED = {}
MCP_PROBE_TIMEOUT = 2.0        # a server that cannot say hello in two seconds will not list tools in thirty
_SCHEMA_TOLD = []
_SENT_FROM_CHAT = {}
_PAGE_TOLD = {}
PAGE_TOLD_TTL_S = 6 * 3600     # "stopped at N pages" is said once per room and kind-set, again after this: it was every 5 minutes (5,812 lines in 24 h for ~15 rooms nothing was moving)
_SANDBOX_CACHE = {"at": 0.0, "value": []}
MARKS = {"done": "✅", "completed": "✅", "in_progress": "⏳", "todo": "◻️", "pending": "◻️"}
_PENDING = {}          # binding key -> message id of the live confirmation prompt
NO_MESSAGE = "no-telegram-message"
_RUN_SINCE = {}        # binding key -> when this turn started running
__all__ = ['McpSession', 'stop_before_removal', 'child_room_ids', 'auto_confirm', '_conversation_cost_uncached', '_conversation_status_uncached', '_newer_than', '_pending_action_uncached', '_sandbox_conversations_uncached', 'agent_control', 'all_conversations', 'body_unknown_keys', 'canvas_run', 'canvas_sb', 'clear_pending', 'collapse_tools', 'conversation_cost', 'conversation_details', 'conversation_status', 'conversations', 'delta_text', 'event_summary', 'event_thought', 'events_target', 'fetch_events', 'find_conversation', 'is_own_echo', 'is_room_key', 'mcp_alive', 'message_text', 'oh_get', 'oh_headers', 'oh_patch', 'oh_post', 'orphan_conversations', 'pending_action', 'project_shape', 'resolve_agent_cid', 'orphan_observation_id', 'rebuild_view', 'respond_confirmation', 'resume_sandbox', 'sandbox_conversations', 'sandbox_events', 'sandbox_for', 'sandbox_state', 'sandboxes', 'sb_get', 'sb_message_count', 'sb_post', 'send_message', 'set_confirmation', 'span_name', 'tasks_of_event', 'think_only', 'tool_summary', 'track_run', 'turn_seconds', 'INTERESTING', 'MAX_EVENT_LIMIT', '_RESOLVED', 'MCP_PROBE_TIMEOUT', '_SCHEMA_TOLD', '_SENT_FROM_CHAT', '_PAGE_TOLD', '_SANDBOX_CACHE', 'MARKS', '_PENDING', 'NO_MESSAGE', '_RUN_SINCE']
