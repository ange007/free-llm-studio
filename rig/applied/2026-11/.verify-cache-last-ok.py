#!/usr/bin/env python3
"""Proves cache_last_ok() + the staleness arithmetic dash_demos() now uses, against the *actual*
cached_warm()/cache_last_ok() functions installed in /usr/local/bin/review-server (LXC 109) by
.routes-purposes-and-demos-staleness.py - not a reimplementation of them.

Runs the real module as import (guarded by `if __name__ == "__main__":` at review-server:5945, so
importing it does not start the HTTP server or touch the demo compose stacks at all). Drives
cached_warm() with a synthetic key and a produce() this script controls, so a "refresh failure" is a
plain exception raised on demand - nothing about the live demo stacks, the MCP path, or the real
"dash_demos" cache key is touched.

Uses the same 5x-TTL relationship dash_demos() uses (see the comment installed at its `return out`),
just with ttl=1s instead of 120s so the whole proof runs in seconds instead of ten minutes; the ratio
being tested - and the code path (cached_warm's refresh() only advancing the timestamp on success,
cache_last_ok() reading that timestamp) - is identical to what dash_demos() runs in production.
"""
import importlib.util
import os
import sys
import time
from importlib.machinery import SourceFileLoader

TARGET = os.environ.get("REVIEW_SERVER", "/usr/local/bin/review-server")

# review-server has no .py suffix, so spec_from_file_location cannot infer a loader on its own -
# an explicit SourceFileLoader is needed even though this is a plain .py-syntax file.
loader = SourceFileLoader("review_server_under_test", TARGET)
spec = importlib.util.spec_from_loader(loader.name, loader)
rs = importlib.util.module_from_spec(spec)
loader.exec_module(rs)

assert hasattr(rs, "cache_last_ok"), "cache_last_ok() missing - run .routes-purposes-and-demos-staleness.py first"

KEY = "verify-staleness-test"
TTL = 1.0
STALE_AFTER = TTL * 5   # same ratio as dash_demos(): 5 * TTL

FAIL = {"on": False}


def produce():
    if FAIL["on"]:
        raise RuntimeError("synthetic refresh failure - forced by this test, nothing external touched")
    return {"ok": True, "at": time.time()}


def is_stale():
    last_ok = rs.cache_last_ok(KEY)
    return last_ok is not None and (time.time() - last_ok) > STALE_AFTER


def main():
    # 1. First call: nothing cached yet, waits for a real produce().
    value = rs.cached_warm(KEY, TTL, produce)
    assert value["ok"] is True
    print("1. cold call: served fresh, is_stale =", is_stale(), "(expect False)")
    assert is_stale() is False

    # 2. Flip produce() to fail, and keep asking past the TTL so cached_warm's own refresh() thread
    #    keeps retrying and keeps failing - exactly the scenario 2.6 measured: "cached_warm will serve
    #    a stale answer indefinitely if the background refresh keeps failing."
    FAIL["on"] = True
    deadline = time.time() + STALE_AFTER + TTL * 3
    flipped = False
    while time.time() < deadline:
        served = rs.cached_warm(KEY, TTL, produce)
        assert served["ok"] is True, "cached_warm must keep serving the stale value while refreshing fails"
        if is_stale():
            flipped = True
            break
        time.sleep(TTL)
    print("2. after %.1fs of failing refreshes: is_stale =" % (STALE_AFTER + TTL * 3), is_stale(),
          "(expect True)")
    assert flipped, "is_stale never flipped true within %.1fs of failing refreshes" % (STALE_AFTER + TTL * 3)

    # 3. Let it succeed again - the very next call whose refresh completes should clear it, because
    #    cache_last_ok() moves forward the moment produce() returns without raising.
    FAIL["on"] = False
    deadline = time.time() + TTL * 4
    cleared = False
    while time.time() < deadline:
        rs.cached_warm(KEY, TTL, produce)
        if not is_stale():
            cleared = True
            break
        time.sleep(TTL)
    print("3. after a successful refresh: is_stale =", is_stale(), "(expect False)")
    assert cleared, "is_stale never cleared after refreshes started succeeding again"

    print("ALL THREE STAGES PASSED: fresh -> stale (on repeated failure) -> fresh again (on recovery)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
