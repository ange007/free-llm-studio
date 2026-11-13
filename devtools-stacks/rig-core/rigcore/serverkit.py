"""`rigcore.serverkit` - the serverkit MCP tool client: `sk_parse`/`sk_call` (design section 3.1,
docs/research/2026-09-29-rig-core-module-design.md, step 07)."""
import json

import requests

from rigcore import common as _common
import rigcore.common.config as _config
import rigcore.common.text as _text


def sk_parse(resp):
    """Extract the answer from an event stream or from plain JSON.

    We look at every `data:` line, not only at the start of the body: a long call arrives after service traffic, and
    the check "the body starts with event:" did not fire on it — and then the result of a run looked like silence
    from serverkit.
    """
    text = _text.utf8_body(resp)
    best = {}
    for line in text.replace(chr(13), "").split(_common.NL):
        if not line.startswith("data:"):
            continue
        try:
            got = json.loads(line[5:].strip())
        except Exception:                                         # noqa: BLE001
            continue
        if isinstance(got, dict) and ("result" in got or "error" in got):
            best = got
    if best:
        return best
    try:
        return json.loads(text) if text.strip() else {}
    except Exception:                                             # noqa: BLE001
        _common.log("run:", "cannot read the serverkit answer: %s" % " ".join(text[:200].split()))
        return {}


def _tool_result(result):
    """Decode the MCP result without dropping later content blocks from list-valued tools."""
    result = result if isinstance(result, dict) else {}
    inner = result.get("structuredContent")
    if isinstance(inner, dict):
        deeper = inner.get("result")
        return deeper if isinstance(deeper, (dict, list)) else inner
    if isinstance(inner, list):
        return inner

    texts = [part.get("text") for part in (result.get("content") or [])
             if isinstance(part, dict) and part.get("text")]
    if not texts:
        return None
    decoded = []
    for text in texts:
        try:
            decoded.append(json.loads(text))
        except Exception:                                         # noqa: BLE001 - preserve the first-block behavior
            try:
                return json.loads(texts[0])
            except Exception:                                     # noqa: BLE001
                return {"output": texts[0], "exit_code": None}
    return decoded[0] if len(decoded) == 1 else decoded


def sk_post(path, form, timeout=1000):
    """POST `form` to one of serverkit-mcp's plain HTTP routes (beside the MCP endpoint, not a tool a room can be offered) and return
    its JSON dictionary, or None. For what only the rig itself asks (`/refresh-deps`)."""
    if not _config.SK_MCP_URL:
        _common.log("run:", "SK_MCP_URL is not set: not calling %s" % path)
        return None
    base = _config.SK_MCP_URL.rstrip("/")
    base = base[:-4] if base.endswith("/mcp") else base
    try:
        resp = requests.post(base + path, data=form, timeout=timeout)
        return resp.json() if resp.status_code == 200 else {"output": resp.text[-400:], "exit_code": None, "error": "HTTP %s" % resp.status_code}
    except Exception as e:                                        # noqa: BLE001
        _common.log("run:", "serverkit did not answer: %s" % str(e)[:120])
        return None


def follow_demos_after_merge(projects):
    """A merge into a project's base branch has just landed: have the app host rebuild the demo stacks that
    are now behind it. Fire and forget on a thread - the build takes minutes and a merge must not wait for
    it - and never an error for the merge: the app host's own timer is the backstop, so a call that
    fails here only delays the demo by a few minutes. Returns the thread (None when nothing was started)."""
    if not projects or not _config.SK_MCP_URL:
        return None
    import threading

    def _go():
        got = sk_call("follow_demos", {}, timeout=1900)
        if got is not None:
            _common.log("demo:", "after the merge of %s: the app host checked the demo stacks" % ", ".join(sorted(projects)))
    thread = threading.Thread(target=_go, name="follow-demos", daemon=True)
    thread.start()
    return thread


def sk_call(tool, args, timeout=1000):
    """Call serverkit with the same tool the agent uses. Returns its dictionary or None.

    The same path, the same test database, the same tree key — the only difference is who pressed. This is needed so
    that "green" is our measurement rather than somebody else's prose that we recognised.
    """
    if not _config.SK_MCP_URL:
        # Rather than `requests.post("")` and an `Invalid URL` traceback that reads like a network
        # fault. Nothing on this host names its own address (see `rig_host_address`), so there is no
        # serverkit to call - name the variable that fixes it instead of failing obscurely.
        _common.log("run:", "SK_MCP_URL is not set and there is no way to find this rig's address - "
                       "add SK_MCP_URL to /etc/rig.conf and restart " + _config.bridge_stack())
        return None
    head = {"Content-Type": "application/json",
            "Accept": "application/json, text/event-stream"}
    try:
        first = requests.post(_config.SK_MCP_URL, headers=head, timeout=30, json={
            "jsonrpc": "2.0", "id": 1, "method": "initialize",
            "params": {"protocolVersion": "2025-06-18", "capabilities": {},
                       "clientInfo": {"name": "bridge", "version": "1"}}})
        sid = first.headers.get("mcp-session-id")
        if sid:
            head["Mcp-Session-Id"] = sid
        requests.post(_config.SK_MCP_URL, headers=head, timeout=30,
                      json={"jsonrpc": "2.0", "method": "notifications/initialized"})
        resp = requests.post(_config.SK_MCP_URL, headers=head, timeout=timeout, json={
            "jsonrpc": "2.0", "id": 2, "method": "tools/call",
            "params": {"name": tool, "arguments": args}})
        got = sk_parse(resp)
        # We close the session after ourselves: the server keeps them, and abandoned ones then answer
        # "unknown or expired session ID" with a 404 — in the log that looks like a broken connection.
        if sid:
            try:
                requests.delete(_config.SK_MCP_URL, headers=head, timeout=15)
            except Exception:                                     # noqa: BLE001
                pass
    except Exception as e:                                        # noqa: BLE001
        _common.log("run:", "serverkit did not answer: %s" % str(e)[:120])
        return None
    if got.get("error"):
        _common.log("run:", "serverkit refused: %s" % str(got.get("error"))[:160])
        return None
    result = got.get("result") or {}
    if not result:
        _common.log("run:", "the serverkit answer has no result: %s"
            % str(sorted(got.keys()))[:120])
        return None
    return _tool_result(result)


__all__ = ['sk_call', 'sk_post', 'sk_parse']
