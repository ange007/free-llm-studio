"""A room's own gateway key: minted at dispatch, revoked when the room is gone.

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

`rpm_limit` 120: the first value, 60, was set when the busiest single minute the *whole* fleet had
ever had was 89 rows (2026-09-07 11:45) and one room's agent was thought to run at a fraction of 60.
Measured later, per key, the busiest honest minutes reach 52-58 requests (a room, and now a reviewer,
each on its own key), so 60 sat inside the noise of its own peak. 120 is about twice that peak and
still binds on a loop; the $2/24h budget is the real ceiling on money (peak measured $0.47/day).

No `tpm_limit`. The largest single request measured was 128723 tokens and the p99 is 78840, so any
tpm number small enough to catch a loop would also refuse a legitimate long-context step, and the rpm
limit already caps a loop. Left off deliberately rather than guessed at.
"""
import io
import json
import os
import socket
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

sys.path.insert(0, "/usr/local/lib")
import rigconf                     # /etc/rig.conf: what differs between rigs


def _this_host_address():
    """This host's own routable address — what a container reaches it on. Mirrors
    `canvas-mcp-servers.host_address`: a connected UDP socket only picks a route, no packet is sent.
    `bootstrap.sh`'s own default for a fresh rig (`RIG_LITELLM_URL`, when the operator names no other
    gateway) is exactly this host's address on port 4000, so a rig with no `LITELLM_URL` recorded gets
    the same guess bootstrap itself would make — never another rig's gateway."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.connect(("192.0.2.1", 9))          # TEST-NET-1, routed nowhere
        return sock.getsockname()[0]
    except OSError:
        return ""
    finally:
        sock.close()


def _derived_gateway():
    address = _this_host_address()
    return "http://%s:4000" % address if address else ""


# No literal fallback: this is precisely the failure `bootstrap.sh`'s own rig.conf comment warns
# against — "a wrong answer here is silent rather than loud: a new rig would quietly spend on
# somebody else's gateway." A rig with no LITELLM_URL recorded gets its own address guessed instead.
GATEWAY = rigconf.get("LITELLM_URL", "") or _derived_gateway()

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
# The rpm limit is a backstop against a runaway loop, not a throttle on honest work. Measured per key, the busiest honest minutes ran at
# 52-58 requests (a room, and now a reviewer, each on its own key) - a limit of 60 sat inside the noise of its own peak and would 429 a
# healthy room on a bad minute. 120 is about twice the measured peak: honest peaks pass with headroom, a loop that doubles its own busiest
# minute still hits it, and the $2/24h budget above (peak measured at $0.47/day) stays the real ceiling on money.
ROOM_RPM_LIMIT = 120

# `mint`'s own round-trip check, and how hard it retries when that check fails.
#
# Measured 2026-09-14, 22:00:43-22:01:00 UTC: `room-outcome-audit` deleted-and-redispatched two
# stranded rooms (94243826/vicus-e2e-60, cc238574/pie-js-15) inside litellm.service's own restart
# window (model-guard restarted it independently, same host, same minute). `/key/generate`
# answered both mints with a key value - `mint` returned it, `dispatch_task` handed it to the room -
# and neither key ever existed in the gateway's DB: both rooms' first real call got
# `401 token_not_found_in_db`. Canvas classifies that `kind: auth, retryable: false`, so nothing
# in the rig re-dispatches a room that dies this way; it just sits dead.
#
# `rig-model-2026-09-14-prisma-engine-death...` (docs/TASKS/done/) fixed the dominant crash-loop
# and capped the rarer remaining case (a deliberate config-reload restart racing an engine death) at
# a 15s `TimeoutStopSec`, down from 90s - so this window is short and, per that task, "increasingly
# rare", not gone. A mint landing inside it is still possible and still needs handling here, not a
# workaround at every caller.
# Every gateway call, not just a mint, survives the proxy restarting under it. Sized to the measured
# window: 10s and 12s on two restarts on 2026-09-21, so four tries with 2+4+8 between them covers it
# with margin. Bounded for the same reason as the mint retry below - a gateway that is down for a real
# reason must still fail, and fail in seconds rather than minutes.
CALL_ATTEMPTS = int(os.environ.get("ROOM_KEY_CALL_ATTEMPTS", "4"))
CALL_BACKOFF = (2, 4, 8)

MINT_VERIFY_ATTEMPTS = 6                     # bounded - a gateway down for another reason must fail
MINT_VERIFY_BACKOFF = (1, 2, 3, 5, 8)        # loudly, not spin. 5 gaps between 6 tries, ~19s added -
# wider than the 15s `TimeoutStopSec` restart window two paragraphs up on purpose: measured live
# 2026-09-16 (room `d1497bf6`), a real restart's dead window (`Stopped` to `Uvicorn running`) was ~12s
# and the old (1, 2, 4) backoff - ~7s total - gave up inside it, dispatching the room keyless. See
# docs/TASKS/proposed/rig-panel-2026-09-16-a-failed-key-mint-dispatches-the-room-anyway.md.

# How young a key has to be for `reap` to refuse to sweep it, whatever the room list says.
#
# Measured on the gateway (LXC 104, `LiteLLM_SpendLogs`), two incidents with one shape. Every one of
# them is a key that *worked* - it authenticated real chat completions - and was then deleted within
# seconds of its own mint, by the sweep, against a room list fetched before that room existed:
#
#     key (8 chars)  room                    minted -> swept   worked first   then refused
#     cf5e1722       cc238574 / pie-js-15    22:00:43 -> 22:01:00   1 call     4, over 46 min
#     a4fa69e6       94243826 / vicus-e2e-60 22:01:00 -> 22:01:00   2 calls    4, over 45 min
#     8b84808c       7e5d05e0 / vicus-e2e-60 03:28:51 -> 03:28:51   2 calls   27, over 14h 31m
#
# and `journalctl -u room-outcome-audit` on this host names it in its own words at 22:01:00 on
# 2026-09-14: `replaced: 94243826 on plan` followed, the same second, by `swept 4 key(s) whose room
# is gone: room-94243826-…, …, room-cc238574-…`. The 22:0x pair was filed as a mint that answered
# success and never landed (`rig-overseer-2026-09-14-a-room-key-mint-can-answer-success-and-never-
# land`); the successful calls above are what rule that out - a key that never reached the DB cannot
# authenticate two completions - so it is this, twice.
#
# 600s is chosen against the gap it has to cover, not against how long a room lives: the whole
# mint -> dispatch -> teardown-of-the-old-room sequence those three keys lost to was 17 seconds, and
# the audit that sweeps runs on a 15-minute timer, so a key spared here waits at most one extra cycle
# before the next run collects it. The cost of being wrong in this direction is one orphaned key
# living a few more minutes; in the other direction it is a room dead for fourteen hours.
REAP_MIN_AGE = 600
                                              # at most before the final attempt - short next to the
                                              # 15s worst-case restart this rides out, and nowhere
                                              # near an infinite retry.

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


def call(path, body=None, method=None, timeout=45, attempts=None):
    """One gateway call. Returns the decoded answer; raises RoomKeyError with the gateway's own words.

    The gateway's refusals are quoted rather than summarised: `400 Key with alias '…' already exists`
    and `403 Virtual key is not allowed to call this route` mean different things to whoever reads the
    log, and a generic "could not mint a key" hides both.

    A refused connection is retried here rather than at each caller, because the gateway restarting is
    this rig's ordinary weather, not an incident: `model-daily-cap` alone restarts it from its own
    30-minute timer, and `model-plan --apply` does the same whenever the policy moves. Measured
    2026-09-21 on two separate restarts: 10s and 12s between systemd's `Stopped` and uvicorn accepting
    connections again - a window every single-shot call falls into sooner or later. `mint` used to be
    the only caller protected; `listing`, `revoke` and `delete` were not, and a sweep that lost its list
    to a routine reload is exactly what `reap` then refuses to act on.

    Only connection-level failures are retried. An `HTTPError` means the gateway answered, and a 403 or
    a 400 answers the same way however many times it is asked.
    """
    data = json.dumps(body).encode() if body is not None else None
    verb = method or ("POST" if data else "GET")
    last = None
    tries = attempts or CALL_ATTEMPTS
    for attempt in range(1, tries + 1):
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
            except Exception:                                      # noqa: BLE001
                said = ""
            raise RoomKeyError("%s %s -> %s %s" % (verb, path, error.code, said))
        except Exception as error:                                 # noqa: BLE001
            # `method or "GET"` here would report a POST as a GET, which is how a mint failure
            # during a gateway reload read as `GET /key/generate`. The verb is decided once, above.
            last = RoomKeyError("%s %s -> %s" % (verb, path, str(error)[:160]))
            if attempt < tries:
                time.sleep(CALL_BACKOFF[min(attempt - 1, len(CALL_BACKOFF) - 1)])
    raise last or RoomKeyError("%s %s -> failed with no error recorded" % (verb, path))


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


def _round_tripped(value, alias):
    """True when `/key/info` can find this key in the gateway's own DB right now.

    The one call a caller's first real request also makes, through the one route this host's
    management key is allowed: `/key/info?key=<value>` looks the key up the same way `/chat/
    completions` would, without spending anything or touching the room's own rpm/budget. Any
    error - 401, 404, whatever the gateway's own wording is at the moment - means "not found",
    which is read as "not landed yet" rather than parsed for a specific status or message: the
    incident this guards against was exactly a mint that answered success and then wasn't there a
    moment later, and the shape of that absence is not worth guessing at precisely.

    A present `key_alias` that disagrees with what was just minted is also a fail - the wrong row
    for the right value would be stranger than a 404 and just as unsafe to hand to a room. An
    *absent* alias (a response shape this code has not seen) does not fail it: the meaningful
    signal is the gateway refusing to find the key at all, not the exact layout of a successful
    answer.
    """
    try:
        got = call("/key/info?key=" + urllib.parse.quote(value, safe=""))
    except RoomKeyError:
        return False
    if not isinstance(got, dict) or not got:
        return False
    info = got.get("info") if isinstance(got.get("info"), dict) else got
    seen_alias = str(info.get("key_alias") or "")
    return (not seen_alias) or seen_alias == alias


def mint(cid, task="", project="", caller="room"):
    """A key for one room. Returns (key_value, alias).

    The attribution rides on the key, not on the room: `metadata.spend_logs_metadata` is merged into
    every request the key makes by the proxy itself, so a room that knows nothing about any of this
    still produces spend rows that name it.

    Retries the whole mint, up to `MINT_VERIFY_ATTEMPTS` times, when `/key/info` cannot immediately
    find the key `/key/generate` just answered with - see `MINT_VERIFY_ATTEMPTS`'s own comment for
    the incident this closes. A caller that gets a value back from this function can treat it as
    real: either it round-tripped, or this raises instead of handing over something that will 401.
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
    last_error = None
    for attempt in range(1, MINT_VERIFY_ATTEMPTS + 1):
        try:
            got = call("/key/generate", {
                "key_alias": alias,
                # `metadata` is what /key/list shows an operator; `spend_logs_metadata` inside it is
                # what the proxy copies onto every request. Both, because they answer different
                # questions.
                "metadata": {"spend_logs_metadata": said, "room": str(cid), "task": str(task or ""),
                             "project": str(project or ""), "minted_at": int(time.time())},
                # `models: []` means every model group, which is what a room needs: it runs on an
                # alias with a fallback chain behind it, and a list here would refuse the chain's
                # second link.
                "models": [],
                "max_budget": ROOM_MAX_BUDGET,
                "budget_duration": ROOM_BUDGET_DURATION,
                "rpm_limit": ROOM_RPM_LIMIT,
                # No `tags`. It is a real field of `GenerateKeyRequest` and this gateway refuses it —
                # measured on the first live dispatch, 2026-09-10:
                #   POST /key/generate -> 403 {"error":{"message":"{'error': 'This feature is only
                #   available for LiteLLM Enterprise users: tags. You must be a LiteLLM Enterprise
                #   user to use this feature. …
                # so `/global/spend/tags` is not a road this licence has. `metadata` and
                # `spend_logs_metadata` carry the same facts and are not gated.
            })
        except RoomKeyError as error:
            last_error = error
        else:
            value = str(got.get("key") or "")
            landed_alias = str(got.get("key_alias") or alias)
            if not value:
                last_error = RoomKeyError("the gateway minted nothing for %s" % alias)
            elif _round_tripped(value, landed_alias):
                return value, landed_alias
            else:
                last_error = RoomKeyError(
                    "minted %s (attempt %d/%d) but /key/info could not find it right after - looks "
                    "like a mint that landed inside a gateway restart, not a real key"
                    % (alias, attempt, MINT_VERIFY_ATTEMPTS))
                # The mint that didn't land may still be a real row under this alias - just not one
                # `/key/info` can see yet. Best-effort cleanup so the next attempt doesn't fail on
                # "alias already exists" instead of retrying the actual problem; a failure here is
                # swallowed and the retry proceeds either way.
                try:
                    call("/key/delete", {"key_aliases": [landed_alias]})
                except RoomKeyError:
                    pass
        if attempt < MINT_VERIFY_ATTEMPTS:
            time.sleep(MINT_VERIFY_BACKOFF[min(attempt - 1, len(MINT_VERIFY_BACKOFF) - 1)])
    raise last_error or RoomKeyError("mint for %s failed with no error recorded" % alias)


def _drop_previews(cid8):
    """A room that ends takes its preview stacks with it. Here, beside the key, for the reason `revoke` already gives for
    `forget`: every way a room ends (delete, abandon, requeue, supersede, audit) already calls it. Started and not waited
    for - the app host is a second ssh away - and never allowed to fail the revoke; `room-preview-gc`'s hourly pass is the
    backstop when this host cannot run it (the bridge container has neither the script nor the key)."""
    script = "/usr/local/bin/room-preview-gc"
    if not os.path.isfile(script):
        return
    try:
        import subprocess
        subprocess.Popen([script, "--room", cid8, "--apply"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, start_new_session=True)
    except Exception:                                              # noqa: BLE001
        pass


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
    _drop_previews(want)
    mine = [row for row in listing() if cid_of(row.get("key_alias")) == want]
    if not mine:
        # The profile still goes. A room can reach here with no key of its own - reaped by
        # `reap`, expired on budget, or never minted because `mint()` raised and the dispatch
        # fell back - and the old early return left its `roomkey-*` profile behind forever,
        # where nothing else would ever look for it (`reap` iterates keys, and `kept()` had no
        # caller at all). `forget` is idempotent and reads a 404 as gone, so this costs one
        # request in the case where there was nothing to do.
        forget(cid)
        return []
    aliases = [str(row["key_alias"]) for row in mine]
    got = call("/key/delete", {"key_aliases": aliases})
    # The copy the canvas keeps for tier switches goes with it. A profile that outlives its key
    # is worse than no profile at all: the next tier switch would install a revoked secret and
    # the room would answer 401, where with no profile it falls back to the shared key and only
    # loses its attribution. Here rather than at the call sites because there are six of them
    # (`review-server` three, `room-outcome-audit` two, plus `reap`) and a seventh will not
    # remember this file.
    forget(cid)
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
    total = {"spend": 0.0, "prompt_tokens": 0, "completion_tokens": 0, "cache_read": 0, "served": {},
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
        # who answered: the day's per-model breakdown (`served`: model as the gateway names it -> successful requests), the record of which
        # models a room talked to
        for model, row in ((((day or {}).get("breakdown") or {}).get("models")) or {}).items():
            done = int(((row or {}).get("metrics") or {}).get("successful_requests") or 0)
            if done:
                total["served"][str(model)] = total["served"].get(str(model), 0) + done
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


def _minted_at(row):
    """When this key was minted, from its own metadata - or 0 when the row cannot say.

    `mint()` writes `metadata.minted_at` on every key it makes, so a row with no such field is one
    this module did not mint (or minted before that field existed). Zero reads as "old" on purpose:
    the young-key grace below exists to protect a key from being swept by a race with its own
    creation, and a key whose age is unknowable is not one that was just created in this run.
    """
    meta = row.get("metadata")
    if not isinstance(meta, dict):
        return 0
    try:
        return int(meta.get("minted_at") or 0)
    except (TypeError, ValueError):
        return 0


def reap(live_cids, spared=None):
    """Revoke every room key whose room is gone. Returns the aliases deleted.

    Hooking teardown is necessary and not sufficient: there are four places that delete a room today
    (`review-server` twice, `room-outcome-audit` twice) and a fifth can appear without anybody
    remembering this file. A key that outlives its room is a second problem, so the sweep is what
    makes it structurally impossible rather than remembered.

    `live_cids` must be the *whole* list of rooms the canvas holds. An empty list is refused rather
    than treated as "no rooms": a canvas that failed to answer would otherwise revoke every key on
    the rig at once.

    A key younger than `REAP_MIN_AGE` is never swept, whatever the list says, and the aliases spared
    that way are appended to `spared` when a caller passes a list in - see `REAP_MIN_AGE` for the
    two incidents that rule is written from. This is the second half of a rule the caller cannot
    hold on its own: `room-outcome-audit` now refetches the room list immediately before the sweep,
    which fixes the one caller that was proven to pass a stale one, but "the list I was handed might
    predate a room that exists" is a property of every caller, including the fifth that this file's
    own docstring says will appear. The grace makes it structurally impossible rather than
    remembered, exactly as the sweep itself does for the four delete sites.
    """
    if live_cids is None:
        raise RoomKeyError("reap needs the list of live rooms, not None")
    live = {str(c).replace("-", "")[:8] for c in live_cids if c}
    if not live:
        raise RoomKeyError("reap refuses an empty room list - it cannot tell 'no rooms' from "
                           "'the canvas did not answer'")
    now = int(time.time())
    stale = []
    for row in listing():
        cid8 = cid_of(row.get("key_alias"))
        if not cid8 or cid8 in live:
            continue
        minted = _minted_at(row)
        if minted and now - minted < REAP_MIN_AGE:
            if spared is not None:
                spared.append("%s (%ds old)" % (str(row.get("key_alias")), now - minted))
            continue
        stale.append(str(row.get("key_alias")))
    if not stale:
        return []
    got = call("/key/delete", {"key_aliases": stale})
    # Same as in `revoke`, for the rooms the canvas no longer lists.
    for alias in stale:
        forget(cid_of(alias))
    return [str(a) for a in (got.get("deleted_keys") or [])]



# ------------------------------------------------------------------ the copy a tier switch reads
#
# `POST /key/{key}/regenerate` would have been the obvious way to survive a tier switch: hand the
# switcher a fresh secret under the existing key's identity and limits. It is Enterprise-gated on this
# licence and refused even to the master key - measured 2026-09-10 on the gateway:
#
#     500 {"error":{"message":"Regenerating Virtual Keys is an Enterprise feature, You must be a
#      LiteLLM Enterprise user to use this feature. If you have a license please set
#      `LITELLM_LICENSE` in your env. ...","type":"internal_server_error","code":"500"}}
#
# So the key is kept instead of re-issued, and it is kept in the one place on this rig that already
# holds LLM secrets encrypted at rest and will hand one back *encrypted*: the canvas's own LLM profile
# store. `GET /api/profiles/<name>` with `X-Expose-Secrets: encrypted` answers with a Fernet token,
# and the `switch_llm` route decrypts whatever it is given
# (`_secrets_exposure.decrypt_incoming_llm_secrets`). So the bridge and the conversation MCP - neither
# of which may hold a management credential - can put a room's own key back on the room without ever
# seeing it.
#
# This adds no new kind of secret to the host. The same store already holds the shared `LITELLM_KEY`
# for every tier profile (`api_key_set: true` on all eight of them), and it is the store the bridge
# already reads through the same header.

CANVAS = rigconf.get("CANVAS_URL", "http://localhost:8000").rstrip("/")

# The profile that carries one room's key. The same rule is written literally in `bridge.py` and in
# `conversation-mcp/server.py`, because those two are containers that cannot import this file: eight
# characters of the room's uuid, which is what every other handle in this module is keyed by.
# `^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$` is what the canvas accepts (`llm_profile_store.py`).
PROFILE_PREFIX = "roomkey-"


def profile_for(cid):
    """`roomkey-<first eight uuid characters>`, or "" when there is no room."""
    got = str(cid or "").replace("-", "")[:8]
    return (PROFILE_PREFIX + got) if got else ""


def _canvas(path, body=None, method=None, headers=None, timeout=45):
    """One canvas call. (status, text) - a 404 from a delete is an answer, not a failure."""
    data = json.dumps(body).encode() if body is not None else None
    head = {"Content-Type": "application/json"}
    head.update(headers or {})
    request = urllib.request.Request(CANVAS + path, data=data,
                                     method=method or ("POST" if data else "GET"), headers=head)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.status, response.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as error:
        try:
            return error.code, error.read().decode("utf-8", "replace")
        except Exception:                                          # noqa: BLE001
            return error.code, ""
    except Exception as error:                                     # noqa: BLE001
        return 0, str(error)[:160]


def remember(cid, value, model="", base_url=""):
    """Keep one room's key so a tier switch can put it back. Returns the profile's name.

    Called once, at dispatch, by the only process that ever holds the value. Raises RoomKeyError with
    the canvas's own words: a room whose key was not kept is a room whose next tier switch silently
    loses its attribution, and that is worth a line in the log rather than a shrug.
    """
    name = profile_for(cid)
    if not name:
        raise RoomKeyError("a room key profile needs the room's uuid")
    if not value:
        raise RoomKeyError("nothing to remember for %s" % name)
    status, said = _canvas("/api/profiles/" + name, {
        # `model` is required by the canvas's LLM model and is not otherwise used: a tier switch takes
        # the api_key from here and the model from the tier it was asked for. It is filled with the
        # room's real model anyway, so an operator reading `/api/profiles` sees something true.
        "llm": {"model": model or "litellm_proxy/code",
                "base_url": base_url or GATEWAY,
                "api_key": value,
                "usage_id": "roomkey"},
        "include_secrets": True})
    if status >= 300:
        raise RoomKeyError("POST /api/profiles/%s -> %s %s" % (name, status, said[:200]))
    return name


def forget(cid):
    """Delete one room's kept key. True when it is gone, which a 404 also means."""
    name = profile_for(cid)
    if not name:
        return False
    status, _said = _canvas("/api/profiles/" + name, method="DELETE")
    return status < 300 or status == 404


def keyless(live_cids):
    """Of the rooms the canvas still holds, the ones the gateway has no key for. Eight-char cids.

    The other half of `REAP_MIN_AGE`: the grace stops the sweep creating this state, and this names
    it when it exists anyway. It is the one check that would have caught the 2026-09-15 incident in
    minutes instead of 14 h 31 m - room `7e5d05e0` kept calling from 03:29:43 to 18:00:19 with a key
    deleted at 03:28:51, and nothing looked, because the refusal rows cannot name a room (the proxy
    resolves `user_api_key_alias` by looking the token up, and the lookup is what failed) while this
    question - which live room has no key? - is answerable from the live list and `/key/list` alone.

    Two states produce it and both deserve the same line in the log:

      * the room's key was revoked under it - it is dead, every call refused, and nothing else will
        say so;
      * the room was dispatched when `mint()` failed and fell back to the shared key - it works, but
        its spend is filed under the shared alias, which is the attribution this module exists for.

    A caller cannot tell those apart from here and should not guess: it reports the room, and the
    room's own state says which it is.
    """
    live = [str(c).replace("-", "")[:8] for c in (live_cids or []) if c]
    if not live:
        return []
    have = set(by_room())
    return [cid8 for cid8 in live if cid8 not in have]


def kept():
    """The room uuids whose key is kept, for the audit that asks whether the two lists agree."""
    status, said = _canvas("/api/profiles")
    if status >= 300:
        return []
    try:
        rows = (json.loads(said) or {}).get("profiles") or []
    except ValueError:
        return []
    return [str(row.get("name"))[len(PROFILE_PREFIX):] for row in rows
            if isinstance(row, dict) and str(row.get("name") or "").startswith(PROFILE_PREFIX)]


# `/api/conversations/search` caps `limit` at 100 - measured 2026-09-22, a larger value is a 422
# ("Input should be less than or equal to 100"), not a bigger page - and answers with `next_page_id`.
# So the whole list is several requests, and SWEEP_PAGES bounds them: a partial list would read as
# "those rooms are gone", which is the one mistake this sweep must not make, so running out of pages
# is a refusal rather than a shorter answer. 13 rooms live here today; 20 pages is 2000.
SEARCH_LIMIT = 100
SWEEP_PAGES = 20


def live_rooms():
    """The eight-character ids of every conversation the canvas holds now, or None when it won't say.

    None and `set()` are different answers on purpose. "The canvas did not answer" and "the canvas
    holds no rooms" lead to opposite decisions in `sweep_profiles`, and collapsing them is exactly
    how a sweep comes to delete everything during a restart. A list this could not read to the end
    is None as well, for the same reason.
    """
    seen, page = set(), ""
    for _ in range(SWEEP_PAGES):
        query = "/api/conversations/search?limit=%d" % SEARCH_LIMIT
        if page:
            query += "&page_id=" + urllib.parse.quote(str(page))
        status, said = _canvas(query)
        if status >= 300 or not said:
            return None
        try:
            got = json.loads(said) or {}
        except ValueError:
            return None
        items = got.get("items")
        if not isinstance(items, list):
            return None
        for row in items:
            if isinstance(row, dict) and row.get("id"):
                seen.add(str(row["id"]).replace("-", "")[:8])
        page = got.get("next_page_id") or ""
        if not page:
            return seen
    return None                          # more pages than SWEEP_PAGES - a partial list is not a list


def sweep_profiles(spared=None):
    """Delete every `roomkey-*` profile whose room is gone. Returns the profile names deleted.

    The other half of `reap`. That sweep is driven by the gateway's key list and therefore cannot
    see a profile with no key behind it - which is precisely the state `revoke`'s no-key path used
    to create, and the state a key that expired on budget leaves. This one is driven by the profile
    list itself (`kept()`), so what it can see is exactly what an operator sees when they open the
    profile picker.

    The live conversation list is refetched **immediately before each deletion**, not once for the
    batch. Deleting the profile of a room that still exists is the expensive mistake here: the room
    keeps working, but its next tier switch silently reinstalls the shared key and the room's spend
    stops naming it - the attribution this whole module exists for. A list that is one dispatch old
    is enough to make that mistake, and a sweep of five profiles is five cheap calls.

    Refuses rather than guesses in both directions a canvas can be unhelpful: no answer at all, and
    an answer of "no rooms" (see `live_rooms`). `spared` collects the profiles left alone and why,
    for a caller that wants to log the pass rather than only its deletions.
    """
    names = kept()
    if not names:
        return []
    deleted = []
    for cid8 in sorted(set(names)):
        live = live_rooms()
        if live is None:
            raise RoomKeyError("the canvas would not list its conversations - no profile is "
                               "deleted on a guess (%d roomkey profiles left alone)" % len(names))
        if not live:
            raise RoomKeyError("the canvas lists no conversations at all - the sweep refuses to "
                               "read that as 'every room is gone'")
        if cid8 in live:
            if spared is not None:
                spared.append("%s%s (its room is still there)" % (PROFILE_PREFIX, cid8))
            continue
        if forget(cid8):
            deleted.append(PROFILE_PREFIX + cid8)
        elif spared is not None:
            spared.append("%s%s (the canvas refused the delete)" % (PROFILE_PREFIX, cid8))
    return deleted
