"""`rigcore.panel.idekey` - the gateway key an IDE uses: one virtual key, shown in the panel, with a daily spending limit and a request rate.

The master key stays on the gateway and is never shown. What the panel can do with the gateway it does with the restricted management
key this host already holds for the rooms' keys (`room_keys.py`: a virtual key allowed only /key/generate, /key/delete, /key/list,
/key/info, /key/update). Nothing new is asked of the gateway and nothing new is shipped to it.

The key is a LiteLLM virtual key with the alias `rig-ide`, every model, `max_budget` per `24h` (the owner sets the dollar figure here;
a new key starts at the house number, 2.00) and an `rpm_limit` (default 30 requests a minute). The two limits cover different things: the
budget bounds PRICED spend only, and a free model costs nothing however often it is asked, so the free-tier quotas the rooms share with
the IDE would be unbounded without the rate. No token-per-minute limit: the largest single request measured on this gateway was 128723
tokens (`room_keys.py`), so any tpm small enough to catch a loop would also refuse a legitimate long-context step; the rate caps the loop.
LiteLLM keeps only a hash of a key after it is made, and `/key/{key}/regenerate` is an Enterprise feature this licence refuses (see
`room_keys.py`), so:
  * the VALUE is kept on this host in `<state dir>/ide-key`, mode 0600, outside every synced tree (the MEGA tree is a cloud account's
    version history). The panel hands it to the browser only when the owner presses show or copy, and never writes it to a log;
  * a reissue is delete-then-generate under the same alias, carrying both limits across: the old key stops authenticating at once.
    If the gateway refuses the generate after the delete, there is no key (the page then offers "create"): never a half-state.
Create, reissue and a limit change run one at a time (`_LOCK`): two clicks cannot both make a key. A generate is never blindly asked
twice: after a failed one the alias is looked up first, because a key that landed with its answer lost has a value nobody holds.

`call(path, body=None, method=None, timeout=45, attempts=None)` is the gateway caller (`room_keys.call`), passed in so this module has no
globals of the panel and a test hands it an in-memory gateway.
"""
import hashlib
import threading
import time
import urllib.parse

import rigcore.common.filestore as _fs

ALIAS = "rig-ide"
KEY_FILE = "ide-key"
DEFAULT_LIMIT = 2.0
DEFAULT_RPM = 30
DURATION = "24h"
MAX_LIMIT = 10000.0
MAX_RPM = 10000
VERIFY_BACKOFF = (1, 2, 3)           # a key made inside a gateway restart is not findable for a few seconds (`room_keys.MINT_VERIFY_*`)
_LOCK = threading.Lock()


class IdeKeyError(Exception):
    """A refusal with a machine `code` and the HTTP `status` it answers with; the text is for a person."""

    def __init__(self, code, text, status=400):
        super().__init__(text)
        self.code, self.status = code, status


def _key_path(folder):
    return "%s/%s" % (folder, KEY_FILE)


def stored(folder):
    """The key this host keeps, or ""."""
    return _fs.read_text(_key_path(folder)).strip()


def _keep_value(folder, value):
    _fs.atomic_write(_key_path(folder), (value + "\n") if value else "", mode=0o600, keep=False)


def mask(value):
    """What may be shown without a press: the prefix and the last four characters."""
    value = str(value or "")
    return ("sk-" if value.startswith("sk-") else "") + "•" * 8 + value[-4:] if len(value) >= 12 else ""


def limit_of(value, default=None):
    """A spending limit as dollars (two decimals), or an IdeKeyError. Blank gives `default` when there is one."""
    if value in (None, "") and default is not None:
        return default
    try:
        number = round(float(value), 2)
    except (TypeError, ValueError):
        raise IdeKeyError("limit", "the limit is a number of dollars") from None
    if not 0 < number <= MAX_LIMIT:
        raise IdeKeyError("limit", "the limit must be above 0 and at most %d dollars" % MAX_LIMIT)
    return number


def rpm_of(value, default=None):
    """A request rate as a whole number of requests a minute, or an IdeKeyError. Blank gives `default` when there is one."""
    if value in (None, "") and default is not None:
        return default
    try:
        number = float(value)
        whole = int(number)                                        # nan and inf raise here
    except (TypeError, ValueError, OverflowError):
        raise IdeKeyError("rpm", "the rate is a number of requests a minute") from None
    if number != whole or not 1 <= whole <= MAX_RPM:
        raise IdeKeyError("rpm", "the rate is a whole number of requests a minute, from 1 to %d" % MAX_RPM)
    return whole


def _row_by_alias(call):
    got = call("/key/list?return_full_object=true&size=10&key_alias=" + urllib.parse.quote(ALIAS, safe=""), attempts=1)
    rows = [row for row in (got.get("keys") or []) if isinstance(row, dict) and row.get("key_alias") == ALIAS]
    return rows[0] if rows else None


def _row_by_value(call, value):
    """The gateway's row for this exact key, or None when it does not know it (a 401/404 reads as "not there").

    Asked by the key's SHA-256, which `/key/info` accepts in place of the key: the value itself never travels in a URL, so it is in no
    access log on the gateway."""
    try:
        got = call("/key/info?key=" + hashlib.sha256(value.encode("utf-8")).hexdigest(), attempts=1)
    except Exception:                                              # noqa: BLE001
        return None
    row = got.get("info") if isinstance(got.get("info"), dict) else got
    return row if isinstance(row, dict) and row.get("key_alias", ALIAS) == ALIAS else None


def _shape(row, has_value, value):
    spent = row.get("spend") if row else None
    return {"ok": True, "alias": ALIAS, "exists": bool(row), "stored": bool(row and has_value), "mask": mask(value) if row and has_value else "",
            "limit": (row or {}).get("max_budget"), "duration": (row or {}).get("budget_duration") or DURATION,
            "rpm": (row or {}).get("rpm_limit"), "rpm_default": DEFAULT_RPM,
            "spent": round(float(spent or 0), 4), "reset_at": str((row or {}).get("budget_reset_at") or ""),
            "blocked": bool((row or {}).get("blocked")), "limit_default": DEFAULT_LIMIT}


def key_status(call, folder):
    """What the page draws: whether the key exists, whether this host holds its value (and its masked form), the limits, the spend."""
    value = stored(folder)
    row = _row_by_value(call, value) if value else None
    if row:
        return _shape(row, True, value)
    return _shape(_row_by_alias(call), False, "")


def _generate(call, body, sleep):
    """`/key/generate`, tried again after a failure only once the alias has been looked up.

    A connection that drops after the gateway made the key loses the answer, and with it the only copy of the value: asking again would be
    refused ("alias exists") and leave a live key nobody can use. Before this runs the alias was free (create checked it, reissue deleted
    it, and `_LOCK` keeps a second writer out), so a row under it afterwards is the one just made: it is deleted and the mint starts again."""
    last = None
    for gap in (0,) + VERIFY_BACKOFF:
        sleep(gap)
        try:
            return call("/key/generate", body, attempts=1)
        except Exception as error:                                 # noqa: BLE001
            last = error
            try:
                if _row_by_alias(call):
                    call("/key/delete", {"key_aliases": [ALIAS]})
            except Exception:                                      # noqa: BLE001 - the next try finds out
                pass
    raise last


def _mint(call, folder, limit, rpm, duration, sleep=time.sleep):
    got = _generate(call, {"key_alias": ALIAS, "models": [], "max_budget": limit, "budget_duration": duration, "rpm_limit": rpm,
                           "metadata": {"purpose": "ide", "minted_at": int(time.time())}}, sleep)
    value = str(got.get("key") or "")
    if not value:
        raise IdeKeyError("minted", "the gateway made no key", 502)
    _keep_value(folder, value)                                           # the only copy of a live key is on disk before anything else is asked
    for gap in (0,) + VERIFY_BACKOFF:
        sleep(gap)
        if _row_by_value(call, value):
            return value
    raise IdeKeyError("unverified", "the key was made but the gateway cannot find it yet; look again in a minute", 502)


def create_key(call, folder, limit=None, rpm=None, sleep=time.sleep):
    limit, rpm = limit_of(limit, DEFAULT_LIMIT), rpm_of(rpm, DEFAULT_RPM)
    if _row_by_alias(call):
        raise IdeKeyError("exists", "there is an IDE key already; reissue it to get a new one", 409)
    _mint(call, folder, limit, rpm, DURATION, sleep)


def reissue(call, folder, sleep=time.sleep):
    """A new key under the alias, the same limits; the old one stops working before the new one is made."""
    old = _row_by_alias(call)
    if not old:
        raise IdeKeyError("missing", "there is no IDE key to reissue; create one", 404)
    limit, rpm = limit_of(old.get("max_budget"), DEFAULT_LIMIT), rpm_of(old.get("rpm_limit"), DEFAULT_RPM)
    call("/key/delete", {"key_aliases": [ALIAS]})
    _keep_value(folder, "")
    _mint(call, folder, limit, rpm, old.get("budget_duration") or DURATION, sleep)


def set_limit(call, folder, limit=None, rpm=None):
    """Change the dollar limit, the rate or both (what is blank is left as it is); at least one has to be named."""
    change = {}
    if limit not in (None, ""):
        change["max_budget"] = limit_of(limit)
    if rpm not in (None, ""):
        change["rpm_limit"] = rpm_of(rpm)
    if not change:
        raise IdeKeyError("limit", "name a limit in dollars, a rate in requests a minute, or both")
    row = _row_by_alias(call)
    if not row:
        raise IdeKeyError("missing", "there is no IDE key; create one", 404)
    value = stored(folder)
    # The gateway's own hash of the key: from its row when it gives one, else from the value kept here. Never the value itself.
    ref = row.get("token") or (hashlib.sha256(value.encode("utf-8")).hexdigest() if value else "")
    if not ref:
        raise IdeKeyError("unkept", "this host cannot tell the gateway which key to change; reissue it", 409)
    call("/key/update", dict(change, key=ref))


def reveal(folder):
    value = stored(folder)
    if not value:
        raise IdeKeyError("unkept", "this host does not hold the key's value; reissue it to get one", 409)
    return value


def key_answer(call, folder, action, data, sleep=time.sleep):
    """`(body, status)` of `/api/dash/ide-key`. `action` is status, create, limit, reissue or reveal; only `reveal` carries the key."""
    try:
        if action == "reveal":
            return {"ok": True, "key": reveal(folder)}, 200
        if action in ("create", "reissue", "limit"):
            with _LOCK:                                    # one writer at a time: two clicks cannot both make (or both delete) the key
                if action == "create":
                    create_key(call, folder, data.get("limit"), data.get("rpm"), sleep)
                elif action == "reissue":
                    reissue(call, folder, sleep)
                else:
                    set_limit(call, folder, data.get("limit"), data.get("rpm"))
        elif action != "status":
            raise IdeKeyError("action", "action must be status, create, limit, reissue or reveal")
        return key_status(call, folder), 200
    except IdeKeyError as error:
        return {"ok": False, "code": error.code, "error": str(error)}, error.status
    except Exception as error:                                     # noqa: BLE001 - the gateway's own words, shown rather than swallowed
        return {"ok": False, "code": "gateway", "error": "the gateway did not do it: %s" % str(error)[:200]}, 502


__all__ = ["ALIAS", "DEFAULT_LIMIT", "DEFAULT_RPM", "IdeKeyError", "create_key", "key_answer", "key_status", "limit_of", "mask", "reissue", "reveal",
           "rpm_of", "set_limit", "stored"]
