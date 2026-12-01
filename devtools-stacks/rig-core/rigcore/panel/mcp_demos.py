"""`rigcore.panel.mcp_demos` - review-server's own MCP client for ServerKit demos (rig-core-2026-09-29
step 32, design section 2/8): raising, listing and asking about a project's own demo stack. Moved out
of `devtools-stacks/host-scripts/review-server` by `rig/rigcore-move`.

Only the six functions moved (`mcp_answer`, `mcp_sweep`, `mcp_call`, `demos_known`, `demos_save`,
`dash_demos`) - `DEMO_STATE`, `DEMO_DIRS`, `SERVERKIT_MCP` and `APP_HOST` stayed in review-server:
none of them is eagerly read at this module's own top level (only inside a function body, which is
always safe - see `rigcore.panel.notices`'s own docstring for the timing reason this matters), so
there was no correctness need to move them, and leaving them keeps this first pass smaller."""
import json
import os
import re
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor

import rigcore.actions.result as _result
import rigcore.common.config as _config
import rigcore.common.filestore as _fs
import rigcore.common.projectlist as _projectlist
import rigcore.panel.stores as _stores
from rigcore import _legacy_panel


def mcp_answer(body):
    """One tools/call answer, read into a payload with an honest `ok`.

    Lifted out of mcp_call so a sweep of many calls in one session reads its answers the same way a
    single button press does.
    """
    answer = json.loads(body)
    if "error" in answer:
        return {"ok": False, "error": str(answer["error"])[:200]}
    payload = "".join(c.get("text", "") for c in (answer.get("result") or {}).get("content", []))
    try:
        data = json.loads(payload)
    except Exception:                                                  # noqa: BLE001
        data = {"output": payload}
    # A refusal is not a success. `sk-run` declines before it runs, so there is no exit code - and
    # `None in (0, None)` read as fine, which is how the demo button came to report `ok: true` on
    # "DENIED: stack 'pie-js-demo' already exists" and then showed nothing at all.
    refused = bool(data.get("denied")) or _result.denied(str(data.get("output") or ""))
    data["ok"] = (data.get("exit_code") in (0, None) and not data.get("error") and not refused)
    if refused and not data.get("error"):
        first = str(data.get("output") or "").strip().splitlines()[:1]
        data["error"] = (first[0] if first else "the application host refused the command")[:200]
    return data
def mcp_sweep(tool, arguments_by_key, timeout=120):
    """Ask one tool about many things over a single MCP session, all at once.

    `mcp_call` opens a session, says hello and closes it again for every call. That is right for a
    button press and wrong for a sweep: asking about three demos cost nine HTTP requests and two
    handshakes that answered nothing. Measured on this host, three names:

        a session per name   0.441s, 9 requests
        one session          0.407s, 5 requests
        one session, at once 0.210s, 5 requests

    The answers are identical in all three. A failure is returned per key rather than raised, so one
    unreachable stack cannot empty the table.
    """
    keys = list(arguments_by_key)
    if not keys:
        return {}
    head = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"}

    def post(payload, session=None):
        headers = dict(head)
        if session:
            headers["mcp-session-id"] = session
        request = urllib.request.Request(_legacy_panel.SERVERKIT_MCP, data=json.dumps(payload).encode(),
                                         headers=headers, method="POST")
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body = response.read().decode()
            for line in body.splitlines():
                if line.startswith("data: "):
                    body = line[6:]
            return response.headers.get("mcp-session-id"), body

    try:
        session, _ = post({"jsonrpc": "2.0", "id": 1, "method": "initialize",
                           "params": {"protocolVersion": "2024-11-05", "capabilities": {},
                                      "clientInfo": {"name": "review-panel", "version": "1"}}})
        post({"jsonrpc": "2.0", "method": "notifications/initialized", "params": {}}, session)
    except Exception as error:                                         # noqa: BLE001
        return {key: {"ok": False, "error": str(error)[:200]} for key in keys}

    def one(pair):
        number, key = pair
        try:
            _, body = post({"jsonrpc": "2.0", "id": number + 2, "method": "tools/call",
                            "params": {"name": tool, "arguments": arguments_by_key[key]}}, session)
            return key, mcp_answer(body)
        except Exception as error:                                     # noqa: BLE001
            return key, {"ok": False, "error": str(error)[:200]}

    with ThreadPoolExecutor(max_workers=min(8, len(keys))) as pool:
        return dict(pool.map(one, enumerate(keys)))
def mcp_call(tool, arguments, timeout=900):
    """Call one serverkit tool over MCP: initialise, then tools/call. No session is kept between calls."""
    head = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"}

    def post(payload, session=None):
        headers = dict(head)
        if session:
            headers["mcp-session-id"] = session
        request = urllib.request.Request(_legacy_panel.SERVERKIT_MCP, data=json.dumps(payload).encode(),
                                         headers=headers, method="POST")
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body = response.read().decode()
            for line in body.splitlines():
                if line.startswith("data: "):
                    body = line[6:]
            return response.headers.get("mcp-session-id"), body

    session, _ = post({"jsonrpc": "2.0", "id": 1, "method": "initialize",
                       "params": {"protocolVersion": "2024-11-05", "capabilities": {},
                                  "clientInfo": {"name": "review-panel", "version": "1"}}})
    post({"jsonrpc": "2.0", "method": "notifications/initialized", "params": {}}, session)
    _, body = post({"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                    "params": {"name": tool, "arguments": arguments}}, session)
    return mcp_answer(body)
def demos_known():
    return _fs.read_json(_legacy_panel.DEMO_STATE, {})
def demos_save(data):
    _fs.write_json(_legacy_panel.DEMO_STATE, data, ensure_ascii=False, indent=1)
def dash_demos():
    """What can be served, and what is being served.

    Candidates are directories that look like something a person could open: an `index.html` inside one of
    the usual output folders. The list is deliberately shallow - a demo is a decision, not a discovery.
    """
    def produce():
        candidates = []
        for root in [p for p in _stores.project_dirs() if p not in _projectlist.CONTAINERS]:
            # rig-panel-compose-demo: a project that ships its own compose.demo.yaml is one demo, the
            # project itself - sk-run builds and serves it from that file, and its index.html folders
            # (pie-js: build/, examples/) are build outputs, not separate demos.
            if os.path.isfile(os.path.join(_legacy_panel.PROJECTS_ROOT, root, "compose.demo.yaml")):
                slug = re.sub(r"[^a-z0-9-]+", "-",
                              root.split("/")[-1].lower()).strip("-")[:14].strip("-")
                candidates.append({"project": root, "subdir": root, "via": "compose.demo.yaml",
                                   "suggested": (slug or "demo") + "-demo"})
                continue
            for name in _legacy_panel.DEMO_DIRS:
                path = os.path.join(_legacy_panel.PROJECTS_ROOT, root, name)
                if os.path.isfile(os.path.join(path, "index.html")):
                    # sk-run accepts `[a-z][a-z0-9-]*` and nothing else, so the suggestion is
                    # lowercased here rather than rejected there (a project called PosterGen would
                    # otherwise offer a name the app host refuses).
                    slug = re.sub(r"[^a-z0-9-]+", "-",
                                  root.split("/")[-1].lower()).strip("-")[:14].strip("-")
                    candidates.append({"project": root, "subdir": "%s/%s" % (root, name),
                                       "suggested": (slug or "demo") + "-demo"})
        # What is up is asked of the application host, not remembered here: a demo raised from the
        # command line is just as up as one raised from this page.
        known = demos_known()
        names = {c["suggested"] for c in candidates} | set(known)
        # The zone a demo's wildcard name lives in, read through the one door every script uses
        # (`DEV_DOMAIN`: `sk-run`, `sk-traefik-route`, `site-watch`): it is this installation's zone,
        # not the code's - a literal publishes this network's TLD into a public export and resolves
        # on no rig that named its own.
        zone = _config.rig_setting("DEV_DOMAIN", "now")
        raised = {}
        # One session, every name at once. It used to be one session per name, which is three HTTP
        # requests and a handshake each; the handshake answered nothing and the waits were serial.
        answers = mcp_sweep("compose_status", {name: {"app": name} for name in sorted(names)},
                            timeout=120)
        for name in sorted(names):
            answer = answers.get(name) or {}
            output = str(answer.get("output") or "")
            # rig-panel-compose-demo: any container of the stack counts, not only `-app-1` - a compose demo's
            # service is named by the project (pie-js: `web`), and `pie-js-demo-web-1` ran for hours while
            # the panel called it not raised.
            if not re.search(r"(?m)^%s-[A-Za-z0-9_.-]+-\d+\s.*\bUp\b" % re.escape(name), output):
                continue
            # `docker compose ps` prints the published port, so the address that needs no DNS is measured
            # rather than remembered: `0.0.0.0:8401->80/tcp`.
            port = ""
            for piece in re.findall(r"0[.]0[.]0[.]0:(\d+)->", output):
                port = piece
                break
            row = dict(known.get(name) or {})
            slug = name[:-5] if name.endswith("-demo") else name
            # The address a person can actually open, in the order they can be trusted: the published
            # port always works, `<name>.<DEV_DOMAIN>` is a LAN-wide wildcard (measured: an
            # `nslookup` of a demo's own name answers this rig's APPHOST), and `.demo.local` resolves
            # nowhere - the app host publishes only the wildcard zone, and its dnsmasq container is
            # not even running. Offering `.demo.local` first is why the demo "did not open".
            # rig-repo-2026-09-27-rig-code-falls-back-to-this-rigs-addresses: this line hardcoded
            # `192.168.1.247` and ignored `APP_HOST` altogether (a second, independent bug from the
            # env var's own name being wrong - see APP_HOST's own definition above) - on another rig it
            # would have opened a demo link into *this* one. `port and APP_HOST` falls to the same
            # wildcard name the no-port branch already uses when APP_HOST is not configured, rather than
            # guessing an address - one fewer link, never a wrong one.
            row["url"] = ("http://%s:%s" % (_legacy_panel.APP_HOST, port)) if (port and _legacy_panel.APP_HOST) else ("http://%s.%s" % (name, zone))
            row["url_alt"] = ("http://%s.%s" % (name, zone)) if port else ""
            own = next((c for c in candidates if c["suggested"] == name), None)
            if own and own.get("via"):
                # rig-panel-compose-demo: what the project says now beats what an older raise remembered.
                row["subdir"], row["via"] = own["subdir"], own["via"]
            row.setdefault("subdir", own["subdir"] if own else "?")
            # Both addresses, always: the name for the machines where mDNS answers, the port for the rest.
            row["url_alt"] = (("http://%s:%s" % (_legacy_panel.APP_HOST, port)) if (port and _legacy_panel.APP_HOST)
                              else row.get("url_alt") or "")
            raised[name] = row
        # `pie-js` has an index.html under two of the DEMO_DIRS, so it was offered twice under one
        # suggested name. The first spelling wins; the duplicate was never a second demo.
        seen, unique = set(), []
        for row in candidates:
            if row["suggested"] in seen:
                continue
            seen.add(row["suggested"])
            unique.append(row)
        return {"candidates": unique, "raised": raised}
    result = _legacy_panel.cached_warm("dash_demos", 120, produce)
    # cached_warm serves the stale answer at once and refreshes behind it - right, but nothing said so
    # if the refresh itself kept failing. cache_last_ok() reads the timestamp cached_warm already keeps
    # (it only advances on a produce() that did not raise), so this costs no new bookkeeping.
    # Threshold 5 * TTL = 600 s: produce()'s own mcp_sweep call times out at 120 s, so one slow-but-
    # eventually-ok refresh cannot cross it - only several failed cycles in a row can.
    last_ok = _legacy_panel.cache_last_ok("dash_demos")
    stale = last_ok is not None and (time.time() - last_ok) > 120 * 5
    out = dict(result)
    out["is_stale"] = stale
    out["stale_since"] = last_ok if stale else None
    return out

__all__ = ['dash_demos', 'demos_known', 'demos_save', 'mcp_answer', 'mcp_call', 'mcp_sweep']
