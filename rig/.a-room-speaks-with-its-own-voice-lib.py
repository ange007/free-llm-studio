#!/usr/bin/env python3
"""Install /usr/local/lib/free-llm/room_keys.py on LXC 109 — the one place that knows how a room's
gateway key is minted, revoked, reaped and read.

Measured on the live gateway before this ran (LiteLLM 1.99.0, 2026-09-10):

    LiteLLM_SpendLogs: rows_total 65293, with spend_logs_metadata 0
    24 h by alias: litellm-internal-health-check 889 | (none) 453 | oh-telegram-1785886085 258
                   — the bridge, the panel, the conversation MCP and all seven rooms share the last one
    LiteLLM_VerificationToken: 8 keys, none of them per room, none with an rpm limit except
                               `workstation` and `pc` (both max_budget 2, rpm_limit 60)

Every shape in the module below was read off this proxy version's own OpenAPI and then proven against
the running gateway, not guessed:

  * `POST /key/generate`  — `key_alias`, `metadata`, `max_budget`, `budget_duration`, `rpm_limit`,
    `models`, `allowed_routes`, `tags` are all real fields of `GenerateKeyRequest`.
  * key-level `metadata.spend_logs_metadata` is merged into every request's metadata by
    `litellm/proxy/litellm_pre_call_utils.py:1411-1421` (`add_key_level_controls`), request keys winning
    over key keys. So a room needs no cooperation at all: its key carries the attribution.
  * `POST /key/delete` takes `{"key_aliases": [...]}` and answers `{"deleted_keys": [...]}`.
  * a duplicate alias is refused — `400 Key with alias '…' already exists. Unique key aliases across
    all keys are required.` — which is why the alias carries the room's uuid and not only the task id:
    `review-server.dispatch_task` deletes a room that left nothing and dispatches the same task again in
    the same second, and two live keys aliased with that task id cannot both exist.
  * `GET /spend/logs/v2?key_alias=…&status_filter=failure&page_size=1` answers `total` (and
    `total_is_capped`), so refusals per room cost one cheap request.
  * a 155-character alias is accepted.

Idempotent: marker MARKER, `.bak-a-room-speaks-with-its-own-voice` beside anything replaced,
`ast.parse` before install, `os.replace` after `fsync`.
"""
import io
import os
import sys

MARKER = "a-room-speaks-with-its-own-voice"

MODULE = r'''"""A room's own gateway key: minted at dispatch, revoked when the room is gone.

Why this exists (measured 2026-09-10 on the gateway, LXC 104):

    LiteLLM_SpendLogs: 65293 rows, 0 of them carrying `spend_logs_metadata`
    every real caller — the bridge, the panel, the conversation MCP, all seven rooms — under one alias

so per-room cost was unknowable, a 429 could not be attributed, and a rotation had to stop everything
at once. A key per room fixes all three, and it costs one request at dispatch and one at teardown.

The privilege boundary, and it is the interesting part
-----------------------------------------------------
`/key/generate` is a management route: the master key can call it, and the master key stays on the
gateway (`review-server.dash_usage` says so in its own docstring: "`/spend/logs` needs the gateway's
master key, and that key stays on the gateway"). Shipping the master to this host to mint room keys
would trade the problem for a worse one.

So this host holds a **different** key: one virtual key whose `user_id` is a `proxy_admin` user and
whose `allowed_routes` is exactly the six routes below. Proven on the live gateway: it mints, lists,
updates and revokes keys, and it is refused everything else —

    /chat/completions -> 403 Virtual key is not allowed to call this route. Only allowed to call
                             routes: ['/key/generate', '/key/delete', '/key/list', '/key/info',
                             '/key/update', '/spend/logs/v2']. Tried to call route: /chat/completions
    /model/new        -> 403 (same shape)

It cannot spend, it cannot route, it cannot read `/etc/litellm`. It can be revoked on its own without
touching the master or any room. `allowed_routes` is checked for every role, admin included
(`litellm/proxy/auth/route_checks.py:is_virtual_key_allowed_to_call_route` — "Applies to all Roles"),
so the restriction is not advisory.

Where the numbers come from
---------------------------
`max_budget` 2.00 USD per `24h`: the whole fleet's worst day in the last seven was $0.265875
(2026-09-09) and its most expensive single request ever was $0.005183. A room is capped at
`max_iterations: 300`, so 300 requests at that worst-ever price is $1.55 — under the cap, while a
runaway loop at fleet-scale prices hits it. The two keys that already carry a budget on this gateway
(`workstation`, `pc`) both use 2, so this is the house number rather than a new one.

`rpm_limit` 60: the busiest single minute the *whole* fleet has ever had was 89 rows
(2026-09-07 11:45), with the health check and up to seven rooms in it. One room's agent is strictly
sequential — one LLM call per step, awaiting the answer — so 60 is roughly fifteen times its real
rate and still binds hard on a loop. `num_retries: 5` with `retry_min_wait: 8` means a legitimate
burst is about 6 requests in a minute.

No `tpm_limit`. The largest single request measured was 128723 tokens and the p99 is 78840, so any
tpm number small enough to catch a loop would also refuse a legitimate long-context step, and the rpm
limit already caps a loop. Left off deliberately rather than guessed at.
"""
import io
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request

GATEWAY = os.environ.get("LITELLM_URL", "http://192.168.1.162:4000")

# The restricted management key. 0600 root, on this host only, and outside every mirror: the tree
# under /mnt/mega is synced to a cloud account whose version history is exactly what `keys.md` says a
# rotation is owed for.
TOKEN_FILE = os.environ.get("ROOM_KEYS_TOKEN", "/var/lib/review-server/room-keys-token")

# The alias the key of a room carries. `room-` is the prefix the reaper sweeps, the eight characters
# are the room's uuid (a duplicate alias is refused by the gateway, and the same task really is
# dispatched twice), and the task id is there so `/key/list` reads as a list of work.
ALIAS_PREFIX = "room-"

# One room, one day. See the module docstring for the measurement behind each number.
ROOM_MAX_BUDGET = 2.00
ROOM_BUDGET_DURATION = "24h"
ROOM_RPM_LIMIT = 60

# Exactly what this host is allowed to ask the gateway for. `.a-room-speaks-with-its-own-voice-mgmt.py`
# holds the same list and brings the live key's `allowed_routes` up to it on every run.
MANAGEMENT_ROUTES = ["/key/generate", "/key/delete", "/key/list", "/key/info", "/key/update",
                     "/user/daily/activity", "/spend/logs/v2"]


class RoomKeyError(RuntimeError):
    """The gateway refused, or there is no token to ask it with."""


def token():
    """The management key, read at call time so a rotation needs no restart."""
    try:
        got = io.open(TOKEN_FILE, encoding="utf-8", errors="replace").read().strip()
    except OSError as error:
        raise RoomKeyError("no management key at %s (%s)" % (TOKEN_FILE, str(error)[:80]))
    if not got:
        raise RoomKeyError("%s is empty" % TOKEN_FILE)
    return got


def call(path, body=None, method=None, timeout=45):
    """One gateway call. Returns the decoded answer; raises RoomKeyError with the gateway's own words.

    The gateway's refusals are quoted rather than summarised: `400 Key with alias '…' already exists`
    and `403 Virtual key is not allowed to call this route` mean different things to whoever reads the
    log, and a generic "could not mint a key" hides both.
    """
    data = json.dumps(body).encode() if body is not None else None
    verb = method or ("POST" if data else "GET")
    request = urllib.request.Request(
        GATEWAY + path, data=data, method=verb,
        headers={"Content-Type": "application/json", "Authorization": "Bearer " + token()})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read()
            return json.loads(raw) if raw.strip() else {}
    except urllib.error.HTTPError as error:
        said = ""
        try:
            said = error.read()[:400].decode("utf-8", "replace")
        except Exception:                                          # noqa: BLE001
            said = ""
        raise RoomKeyError("%s %s -> %s %s" % (verb, path, error.code, said))
    except Exception as error:                                     # noqa: BLE001
        # `method or "GET"` here would report a POST as a GET, which is how a mint failure
        # during a gateway reload read as `GET /key/generate`. The verb is decided once, above.
        raise RoomKeyError("%s %s -> %s" % (verb, path, str(error)[:160]))


def alias_for(cid, task=""):
    """`room-<first eight of the uuid>-<task id>`, inside the 155 characters the gateway accepts."""
    stem = ALIAS_PREFIX + str(cid or "").replace("-", "")[:8]
    if not task:
        return stem
    return (stem + "-" + str(task))[:150]


def cid_of(alias):
    """The eight uuid characters out of an alias this module wrote, or "" for anybody else's."""
    got = str(alias or "")
    if not got.startswith(ALIAS_PREFIX):
        return ""
    return got[len(ALIAS_PREFIX):].split("-")[0][:8]


def mint(cid, task="", project="", caller="room"):
    """A key for one room. Returns (key_value, alias).

    The attribution rides on the key, not on the room: `metadata.spend_logs_metadata` is merged into
    every request the key makes by the proxy itself, so a room that knows nothing about any of this
    still produces spend rows that name it.
    """
    if not cid:
        raise RoomKeyError("a room key needs the room's uuid")
    alias = alias_for(cid, task)
    said = {
        "room": str(cid),
        "task": str(task or ""),
        "project": str(project or ""),
        "caller": str(caller or "room"),
    }
    got = call("/key/generate", {
        "key_alias": alias,
        # `metadata` is what /key/list shows an operator; `spend_logs_metadata` inside it is what the
        # proxy copies onto every request. Both, because they answer different questions.
        "metadata": {"spend_logs_metadata": said, "room": str(cid), "task": str(task or ""),
                     "project": str(project or ""), "minted_at": int(time.time())},
        # `models: []` means every model group, which is what a room needs: it runs on an alias with a
        # fallback chain behind it, and a list here would refuse the chain's second link.
        "models": [],
        "max_budget": ROOM_MAX_BUDGET,
        "budget_duration": ROOM_BUDGET_DURATION,
        "rpm_limit": ROOM_RPM_LIMIT,
        # No `tags`. It is a real field of `GenerateKeyRequest` and this gateway refuses it —
        # measured on the first live dispatch, 2026-09-10:
        #   POST /key/generate -> 403 {"error":{"message":"{'error': 'This feature is only available
        #   for LiteLLM Enterprise users: tags. You must be a LiteLLM Enterprise user to use this
        #   feature. …
        # so `/global/spend/tags` is not a road this licence has. `metadata` and
        # `spend_logs_metadata` carry the same facts and are not gated.
    })
    value = str(got.get("key") or "")
    if not value:
        raise RoomKeyError("the gateway minted nothing for %s" % alias)
    return value, str(got.get("key_alias") or alias)


def revoke(cid):
    """Every key this module minted for one room. Returns the aliases the gateway says it deleted.

    Revoking by alias rather than by value: the value is handed to the room and deliberately not kept
    anywhere, so the alias is the only handle teardown has — which is the reason the alias carries the
    room's uuid.

    A revoked key does not lose its history: the spend row keeps `user_api_key_alias` in its own
    metadata, so what the room cost stays readable after the key is gone. Verified on the live
    gateway: the probe row `gen-1789034063-…` still reads `alias rig13-probe-room` after the key was
    deleted.
    """
    want = cid_of(ALIAS_PREFIX + str(cid or "").replace("-", "")[:8]) or \
        str(cid or "").replace("-", "")[:8]
    if not want:
        return []
    mine = [row for row in listing() if cid_of(row.get("key_alias")) == want]
    if not mine:
        return []
    aliases = [str(row["key_alias"]) for row in mine]
    got = call("/key/delete", {"key_aliases": aliases})
    return [str(a) for a in (got.get("deleted_keys") or [])]


def listing():
    """Every room key the gateway holds, newest first: alias, spend, caps and metadata.

    `return_full_object` is what carries `spend` and `metadata`; without it the answer is aliases
    alone and the panel would have nothing to show.
    """
    out = []
    page = 1
    while page <= 10:
        got = call("/key/list?return_full_object=true&size=100&page=%d" % page)
        rows = got.get("keys") or []
        for row in rows:
            if not isinstance(row, dict):
                continue
            if not str(row.get("key_alias") or "").startswith(ALIAS_PREFIX):
                continue
            out.append(row)
        if len(rows) < 100:
            break
        page += 1
    return out


def by_room():
    """{first eight uuid characters: {alias, spend, task, project, budget, rpm}} for every room key."""
    out = {}
    for row in listing():
        cid8 = cid_of(row.get("key_alias"))
        if not cid8:
            continue
        meta = row.get("metadata") or {}
        said = (meta.get("spend_logs_metadata") or {}) if isinstance(meta, dict) else {}
        out[cid8] = {
            "alias": str(row.get("key_alias") or ""),
            # The key's hash, not its value: it is what `/user/daily/activity?api_key=` wants, and it
            # grants nothing. The value was handed to the room and deliberately kept nowhere.
            "token": str(row.get("token") or ""),
            "spend": float(row.get("spend") or 0.0),
            "max_budget": row.get("max_budget"),
            "rpm_limit": row.get("rpm_limit"),
            "task": str(said.get("task") or (meta.get("task") if isinstance(meta, dict) else "") or ""),
            "project": str(said.get("project") or ""),
        }
    return out


def activity(key_hash, days=14):
    """What one key did: spend, tokens, and how many requests succeeded and were refused.

    One request per room, and it answers everything the rooms page needs. The obvious routes were
    both refused on this licence — measured 2026-09-10:

        GET /key/spend/report    -> 403 /spend/report endpoint You must be a LiteLLM Enterprise user
                                       to use this feature.
        GET /global/spend/report -> 400 (same words)

    `/user/daily/activity` is not gated and gives more: a per-model breakdown as well as the totals.

    It also repairs something this change broke. Installing a room's key means calling `switch_llm`,
    and a switched conversation loses its canvas-side token counters — measured on the first keyed
    room: `usage_to_metrics` held `condenser` and no `default` at all, where an unswitched room of
    the same age held `default prompt=5487387 completion=34109 cache_read=4615611`. The gateway
    counted the same traffic anyway and counts it per key, so the page reads the tokens from here
    instead. That is the better source in any case: it is what the gateway billed, not what the
    agent server believes it asked for.
    """
    if not key_hash:
        return {}
    query = {
        "api_key": key_hash,
        "start_date": time.strftime("%Y-%m-%d", time.localtime(time.time() - days * 86400)),
        "end_date": time.strftime("%Y-%m-%d", time.localtime(time.time() + 86400)),
    }
    got = call("/user/daily/activity?" + urllib.parse.urlencode(query), timeout=60)
    total = {"spend": 0.0, "prompt_tokens": 0, "completion_tokens": 0, "cache_read": 0,
             "requests": 0, "ok": 0, "refusals": 0}
    for day in (got.get("results") or []):
        m = (day or {}).get("metrics") or {}
        total["spend"] += float(m.get("spend") or 0.0)
        total["prompt_tokens"] += int(m.get("prompt_tokens") or 0)
        total["completion_tokens"] += int(m.get("completion_tokens") or 0)
        total["cache_read"] += int(m.get("cache_read_input_tokens") or 0)
        total["requests"] += int(m.get("api_requests") or 0)
        total["ok"] += int(m.get("successful_requests") or 0)
        total["refusals"] += int(m.get("failed_requests") or 0)
    return total


def counted(alias, status=None, days=7):
    """How many rows one alias has, optionally only the refused ones. (count, capped).

    `page_size=1` is deliberate: the answer wanted is `total`, and asking for the rows themselves
    would move megabytes to count them. `total_is_capped` is carried through because a capped total
    is a floor, not a number, and a panel that shows a floor as a count is lying quietly.
    """
    if not alias:
        return 0, False
    query = {
        "start_date": time.strftime("%Y-%m-%d", time.localtime(time.time() - days * 86400)),
        "end_date": time.strftime("%Y-%m-%d", time.localtime(time.time() + 86400)),
        "key_alias": alias,
        "page_size": "1",
    }
    if status:
        query["status_filter"] = status
    got = call("/spend/logs/v2?" + urllib.parse.urlencode(query), timeout=60)
    return int(got.get("total") or 0), bool(got.get("total_is_capped"))


def reap(live_cids):
    """Revoke every room key whose room is gone. Returns the aliases deleted.

    Hooking teardown is necessary and not sufficient: there are four places that delete a room today
    (`review-server` twice, `room-outcome-audit` twice) and a fifth can appear without anybody
    remembering this file. A key that outlives its room is a second problem, so the sweep is what
    makes it structurally impossible rather than remembered.

    `live_cids` must be the *whole* list of rooms the canvas holds. An empty list is refused rather
    than treated as "no rooms": a canvas that failed to answer would otherwise revoke every key on
    the rig at once.
    """
    if live_cids is None:
        raise RoomKeyError("reap needs the list of live rooms, not None")
    live = {str(c).replace("-", "")[:8] for c in live_cids if c}
    if not live:
        raise RoomKeyError("reap refuses an empty room list - it cannot tell 'no rooms' from "
                           "'the canvas did not answer'")
    stale = []
    for row in listing():
        cid8 = cid_of(row.get("key_alias"))
        if cid8 and cid8 not in live:
            stale.append(str(row.get("key_alias")))
    if not stale:
        return []
    got = call("/key/delete", {"key_aliases": stale})
    return [str(a) for a in (got.get("deleted_keys") or [])]


def caller_header(caller, task="", room=""):
    """The header a caller that cannot have a key of its own sends instead.

    `x-litellm-spend-logs-metadata` is read into the request's `spend_logs_metadata` by
    `litellm/proxy/litellm_pre_call_utils.py:998`, so the bridge's own calls, the panel's own calls
    and the conversation MCP's stop sharing one indistinguishable row shape even while they share a
    key. It is a name, not a credential — nothing here is secret.

    `via: "header"` is a witness, not decoration. A room carries both a key (whose
    `spend_logs_metadata` the proxy merges in by itself) and this header, and the two produce nearly
    the same dictionary; the field says which of the two paths actually reached the row, which is the
    difference between "the key works" and "the key works and so does the header".
    """
    said = {"caller": str(caller), "via": "header"}
    if task:
        said["task"] = str(task)
    if room:
        said["room"] = str(room)
    return {"x-litellm-spend-logs-metadata": json.dumps(said, sort_keys=True)}
'''


def install(path, text):
    """Write `text` to `path` atomically, keeping a .bak of whatever was there."""
    import ast
    ast.parse(text)                                                # a broken module is not installed
    folder = os.path.dirname(path)
    if not os.path.isdir(folder):
        os.makedirs(folder, 0o755)
    if os.path.exists(path):
        old = io.open(path, encoding="utf-8", errors="replace").read()
        if MARKER in old and old == text:
            print("already installed and identical: %s" % path)
            return False
        backup = path + ".bak-" + MARKER
        if not os.path.exists(backup):
            with io.open(backup, "w", encoding="utf-8") as handle:
                handle.write(old)
            print("kept %s" % backup)
    tmp = path + ".tmp-" + MARKER
    with io.open(tmp, "w", encoding="utf-8") as handle:
        handle.write(text)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(tmp, path)
    os.chmod(path, 0o644)
    print("installed %s (%d bytes)" % (path, len(text)))
    return True


def main():
    target = "/usr/local/lib/free-llm/room_keys.py"
    body = MODULE.replace("MARKER_PLACEHOLDER", MARKER)
    assert "def mint(" in body and "def revoke(" in body and "def reap(" in body, "module is not whole"
    assert MARKER in __doc__, "the marker must name the change"
    install(target, body)
    # It has to import where the callers will import it from.
    sys.path.insert(0, os.path.dirname(target))
    import room_keys                                               # noqa: PLC0415
    print("import ok: alias_for('bf532be6-9cc0-4316-a661-b95c4390feb3','vicus-arch-46') = %s"
          % room_keys.alias_for("bf532be6-9cc0-4316-a661-b95c4390feb3", "vicus-arch-46"))
    print("           cid_of(that) = %s" % room_keys.cid_of(
        room_keys.alias_for("bf532be6-9cc0-4316-a661-b95c4390feb3", "vicus-arch-46")))
    print("           budget %s/%s  rpm %s" % (room_keys.ROOM_MAX_BUDGET,
                                               room_keys.ROOM_BUDGET_DURATION,
                                               room_keys.ROOM_RPM_LIMIT))
    print("           caller_header('panel') = %s" % room_keys.caller_header("panel"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
